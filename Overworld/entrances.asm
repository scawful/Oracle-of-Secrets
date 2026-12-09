; =========================================================
; Custom Entrance Tile Types
; Can use eithe vanilla map16 @ $0F8000
; Or ZS Expanded @ $3D8000

if !SPECIAL_OVERWORLD_NATIVE == 1
Map16Definitions = !LYRA_CURRENT_MAP16_DEFINITIONS
else
Map16Definitions = $3D8000
endif
Overworld_DrawMap16_Anywhere = $1BC983
Overworld_MemorizeMap16Change = $0EDD40
Interface_PrepAndDisplayMessage = $0FFDAA
Overworld_EntranceTileIndex = $1BBA71
Overworld_EntranceScreens = $1BB96F
Overworld_Entrance_ID = $1BBB73

pushpc
org $1BBBF4 ; @hook module=Overworld
  JSL Overworld_UseEntranceEntry
  RTL
pullpc

Overworld_UseEntranceEntry:
{
  PHB : PHK : PLB
  JSL Overworld_UseEntrance
  PLB
  RTL
}

Overworld_UseEntrance:
{
  REP #$31

  LDA.b $20 : CLC : ADC.w #$0007 : STA.b $00
  SEC : SBC.w $0708 : AND.w $070A
  ASL #3
  STA.b $06

  LDA.b $22 : LSR #3 : STA.b $02
  SEC : SBC.w $070C : AND.w $070E
  CLC : ADC.b $06

  TAY
  TAX

  LDA.l $7E2000, X
  ASL #3
  TAX

  LDA.b $2F : AND.w #$00FF : BEQ .facing_up_entry
    BRL .not_facing_up
  .facing_up_entry
  ; Active UP-intent gate:
  ; - In live overworld gameplay ($10 == $09), require UP ($08) held in $F0 or
  ;   active Pegasus Boots dash ($0372 != 0). Stops standing still, swinging the
  ;   sword/items, or sword-charge strafing (Left/Right/Down) from opening doors
  ;   or sucking Link into flat-wall doorways.
  ; - In zeroed-RAM standalone unit harnesses ($10 != $09), neutral ($F0&$0F==0)
  ;   still passes while any explicit non-UP direction is rejected.
  LDA.b $F0 : AND.w #$000F : BEQ .up_neutral
  BIT.w #$0008 : BNE .up_input_ok
    BRL .no_door
  .up_neutral
  LDA.b $10 : AND.w #$00FF : CMP.w #$0009 : BNE .up_input_ok
  LDA.w $0372 : AND.w #$00FF : BNE .up_input_ok
    BRL .no_door
  .up_input_ok

  ; Sea Zora / Lyra Sea door cells ($90 temple gate, $A0 village huts, $AD ship cabin).
  JSL SeaZoraRegion_DoorCell : BCC .not_sea_zora_region
if defined("SPECIAL_OVERWORLD_SHRINE_BEACH")
if read2($1BBB71) == $069A
    BEQ .sea_zora_enter
    ; Restore the carry of the final unsuccessful registration comparison.
    CMP.l Overworld_ExpandedEntranceTileIndex : LDX.w #$FFFE : SEP #$30 : RTL
    .sea_zora_enter
endif
endif
    JMP FindEntrance
  .not_sea_zora_region
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
    #Lyra_SemanticEntranceSite2:
    JSL Lyra_SemanticEntrance2
elseif defined("ABYSS_TILE16_BANK_ACTIVE")
    JSL AbyssTile16_Read2|$800000
else
    LDA.l Map16Definitions+2, X
endif
    AND.w #$41FF : CMP.w #$00E9 : BNE .not_left_plain_door
      TYX
      JSL OverworldDoor_FindOpenStyle : BCS .styled
      BRA .check_right_neighbor
    .not_left_plain_door
    CMP.w #$0149 : BEQ .left_side_castle_door
    CMP.w #$0169 : BEQ .left_side_castle_door

    .check_right_neighbor
    TYX

    LDA.l $7E2002, X
    ASL #3
    TAX

if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
    #Lyra_SemanticNeighborSite0:
    JSL Lyra_SemanticNeighbor0
elseif defined("ABYSS_TILE16_BANK_ACTIVE")
    JSL AbyssTile16_Read0|$800000
else
    LDA.l Map16Definitions+0, X
endif
    AND.w #$41FF : CMP.w #$4149 : BEQ .right_side_castle_door

    CMP.w #$4169 : BEQ .right_side_castle_door

if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
    CMP.w #$40E9 : BEQ .right_plain_door
    BRL .check_neighbor_door_type
    .right_plain_door
else
    CMP.w #$40E9 :  BNE .check_door_type
endif

    DEY
    DEY
    TYX
    JSL OverworldDoor_FindOpenStyle : BCS .styled
      ; Never stamp vanilla house open-door tiles ($0DA4/$0DA6) onto non-door
      ; scenery that shares char $00E9/$40E9 (e.g. SW $99 Pirate Ship stairs).
      INY
      INY
      TYX
      LDA.l $7E2002, X
      ASL #3
      TAX
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
      BRL .check_neighbor_door_type
else
      BRL .check_door_type
endif

    .styled
if defined("PART00_POLISH_DEFINED")
    JSL Part00_CheckIntroClosedDoor : BCC +
      RTL
    +
endif
    PHY
    JSL Overworld_DrawMap16_Persist
    PLA
    STA.l $7E2002, X
    LDY.w #$0002 : JSL Overworld_DrawMap16_Anywhere

    SEP #$30

    ; SFX3.15
    LDA.b #$15 : STA.w $012F

    LDA.b #$01 : STA.b $14

    RTL

  .not_facing_up
  BRA .check_door_type

  .right_side_castle_door
  DEY
  DEY

if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  ; Y now names the legacy left door/registration cell (original Y-2),
  ; but X still names the neighbor definition read at original Y+2.
  ; Keep legacy Y on this call's stack while the gate uses source-query Y.
  PHY
  INY : INY : INY : INY
  BRA .castle_source_context
endif

  .left_side_castle_door
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  PHY
  .castle_source_context
endif
  STZ.w $0692 : AND.w #$03FF : CMP.w #$0169 : BNE .open_this_castle_door
    ; With the D7 rescue flag, GameState 3 behaves like 2 here (decisions.org).
    LDA.l $7EF3C5 : AND.w #$000F : CMP.w #$0004
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
    BCS .check_castle_door_type
else
    BCS .check_door_type
endif
      LDA.w #$0018 : STA.w $0692
  .open_this_castle_door
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  PLY ; restore the original door cell before any native door behavior
endif
  TYA : SEC : SBC.w #$0080 : STA.w $0698

  SEP #$20

  ; SFX3.15
  LDA.b #$15 : STA.w $012F

  STZ.b $B0
  STZ.w $0690

  LDA.b #$0C : STA.b $11

  SEP #$30

  RTL

if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  .check_castle_door_type
  #Lyra_SemanticCastleSite4:
  JSL Lyra_SemanticEntrance4 : AND.w #$01FF : STA.b $00
  #Lyra_SemanticCastleSite6:
  JSL Lyra_SemanticEntrance6 : AND.w #$01FF : STA.b $02
  PLY ; rejected castle queries retain legacy Y for registration lookup
  BRA .door_words_ready
  .check_neighbor_door_type
  #Lyra_SemanticNeighborSite4:
  JSL Lyra_SemanticNeighbor4 : AND.w #$01FF : STA.b $00
  #Lyra_SemanticNeighborSite6:
  JSL Lyra_SemanticNeighbor6 : AND.w #$01FF : STA.b $02
  BRA .door_words_ready
endif
  .check_door_type
if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
  #Lyra_SemanticPlainSite4:
  JSL Lyra_SemanticEntrance4 : AND.w #$01FF : STA.b $00
  #Lyra_SemanticPlainSite6:
  JSL Lyra_SemanticEntrance6 : AND.w #$01FF : STA.b $02
  .door_words_ready
elseif defined("ABYSS_TILE16_BANK_ACTIVE")
  JSL AbyssTile16_Read4|$800000 : AND.w #$01FF : STA.b $00
  JSL AbyssTile16_Read6|$800000 : AND.w #$01FF : STA.b $02
else
  LDA.l Map16Definitions+4, X : AND.w #$01FF : STA.b $00
  LDA.l Map16Definitions+6, X : AND.w #$01FF : STA.b $02
endif

  ; Strict directional doorway gate: north-facing doorways ONLY trigger while
  ; facing UP ($2F == $00). Facing LEFT ($04), RIGHT ($06), or DOWN ($02) never
  ; scans ValidDoorTypesExpanded (stops cheap sideways/downward proximity suction
  ; on flat-wall and symmetric-tile entrances). Only explicit directional special
  ; entrances (Wayward Village Tavern back door facing DOWN) run when $2F != $00.
  LDA.b $2F : AND.w #$00FF : BEQ .facing_up_door_checks
    ; Wayward Village Tavern back entrance (E43 at x=45..46, y=34..35):
    ; works with both legacy $05D3-$05D6 and seamless Palette-7 north eave tiles
    ; (where solid $0D5 ridge stops Link's hitbox at $20=$0A20..$0A2F, cell $115A/$115C).
    CMP.w #$0002 : BNE .reject_non_up
    LDA.b $F0 : AND.w #$000F : BEQ .down_neutral
    BIT.w #$0004 : BNE .down_input_ok
      BRL .no_door
    .down_neutral
    LDA.b $10 : AND.w #$00FF : CMP.w #$0009 : BNE .down_input_ok
    LDA.w $0372 : AND.w #$00FF : BEQ .reject_non_up
    .down_input_ok
    LDA.w $040A : CMP.w #$0023 : BNE .reject_non_up
    CPY.w #$11DA : BEQ .bar_back_direct
    CPY.w #$11DC : BEQ .bar_back_enter
    LDA.b $20 : CMP.w #$0A20 : BCC .reject_non_up
    CPY.w #$115A : BEQ .bar_back_enter
    CPY.w #$115C : BNE .reject_non_up
    .bar_back_enter
      LDY.w #$11DA
    .bar_back_direct
      JMP FindEntrance
    .reject_non_up
      BRL .no_door

  .facing_up_door_checks
if !ENABLE_SKY_OVERWORLD_ROUTE == 1
  ; OW $87 Ent 0x29 (mpos=$049E left Tile16 $025F, mpos=$04A0 right Tile16 $0264).
  ; Sealed until Tempest Harp Act 3 unseals !SkyQuest_D8GateOpen in SkyQuestFlags ($7EF484).
  LDA.w $040A : CMP.w #$0087 : BNE .not_sky87_gate
    CPY.w #$049E : BEQ .sky87_left_pair
    CPY.w #$04A0 : BNE .not_sky87_gate
      TYX : LDA.l $7E2000, X : AND.w #$3FFF : CMP.w #$0264 : BNE .not_sky87_gate
      DEY : DEY
      BRA .sky87_gate_state
    .sky87_left_pair
      TYX : LDA.l $7E2000, X : AND.w #$3FFF : CMP.w #$025F : BEQ .sky87_gate_state
      LDA.b $00 : CMP.w #$0109 : BNE .not_sky87_gate
      LDA.b $02 : CMP.w #$0114 : BNE .not_sky87_gate
    .sky87_gate_state
if defined("SKY_QUEST_SRAM_DEFINED")
      LDA.l SkyQuestFlags : AND.w #$00FF : BIT.w #!SkyQuest_D8GateOpen : BNE .sky87_enter
        SEP #$20
        LDA.w $04B8 : BNE .sky87_blocked
          LDA.b #$01 : STA.w $04B8
          LDA.b #$3C : STA.w $012E ; SFX2.3C sealed chime (throttled per bump)
        .sky87_blocked
        BRL .message_received
    .sky87_enter
endif
      JMP FindEntrance
  .not_sky87_gate

if !DISABLE_ITEMS == 0 && !DISABLE_DUNGEON == 0
  ; OW $84 Loomi Temple (Expanded OW Ent $5E:8000 eid=0x89 -> $0129, mpos=$039E/$03A0)
  ; & Wind Tribe Tower (east half $85, vanilla Ent 111/3 eid=0x71 -> $00F7, mpos=$0564/$0566).
  LDA.w $040A : CMP.w #$0084 : BNE .scan_door_types
    JSL SkyElev_CheckOw84Door : BCC .scan_door_types
    JMP FindEntrance
  .scan_door_types
endif
endif

  ; Shrine of Courage ($A6) right arch cell:
  ; Live 7338991e temple arch sits at cy=6 ($036C, cx=54, cy=6 -> $FA8 with east jamb $FA5 $00F8/$00F9);
  ; also accept legacy pre-stair cell $046C (cx=54, cy=8) under the same strict $FA5 jamb guard.
  LDA.w $040A : CMP.w #$00A6 : BNE .not_courage_right
    CPY.w #$036C : BEQ .courage_right_jamb
    CPY.w #$046C : BNE .not_courage_right
    .courage_right_jamb
    LDA.b $00 : CMP.w #$00F8 : BNE .not_courage_right
    LDA.b $02 : CMP.w #$00F9 : BNE .not_courage_right
    JMP FindEntrance
  .not_courage_right

  ; Mt. Crenel caves (parent $36 = OW $36/$37/$3E/$3F). Either cave style works
  ; at any registered cell; register each entrance at the cave's top-left tile:
  ; - Crimson 2x2 (vanilla art): mouth row $04F6/$04FF, registered on $04F6.
  ;   Probe on $04F6 -> Y; probe on $04FF -> Y-2.
  ; - Stone lintel 3x2: $FF3/$FF4/$FF5 over $FF6/$FF7/$FF8, registered on $FF3.
  ;   $FF7's bottom half is solid, so Link stops in the row below and the probe
  ;   lands on the portal's bottom row. Accept Link centered under the dark arch:
  ;   Y on $FF7 (Y+2 = $FF8) with X low nibble < 8 (-> Y-$82), or Y on $FF6
  ;   (Y+2 = $FF7) with X low nibble >= 8 (-> Y-$80).
  ; A probe that matches no registration falls through FindEntrance's benign
  ; not-found exit, so decorative copies of either style never warp.
  LDA.w $040A : CMP.w #$0036 : BNE .not_crenel_cave
    TYX : LDA.l $7E2000, X
    CMP.w #$04F6 : BEQ .crenel_enter
    CMP.w #$04FF : BNE .crenel_lintel_probe
      DEY : DEY
      BRA .crenel_enter
    .crenel_lintel_probe
    ; Lintel portal: match the bottom Tile8 door words of the cell at Y+2
    ; ($00/$02, flips masked), the same contract as the $B0 shrine arches.
    LDA.b $22 : AND.w #$0008 : BNE .crenel_lintel_jamb
      ; Y on dark arch $FF7, Y+2 on east jamb $FF8 (chars $0EA/$0E9).
      LDA.b $00 : CMP.w #$00EA : BNE .not_crenel_cave
      LDA.b $02 : CMP.w #$00E9 : BNE .not_crenel_cave
      TYA : SEC : SBC.w #$0082 : TAY
      BRA .crenel_enter
    .crenel_lintel_jamb
      ; Y on west jamb $FF6, Y+2 on dark arch $FF7 (chars $0F5/$0F5).
      LDA.b $00 : CMP.w #$00F5 : BNE .not_crenel_cave
      LDA.b $02 : CMP.w #$00F5 : BNE .not_crenel_cave
      TYA : SEC : SBC.w #$0080 : TAY
    .crenel_enter
    JMP FindEntrance
  .not_crenel_cave

  ; Goron Mines & Storage doors ($36, entrance $27 at $0EA0 and $5F at $188E):
  ; The Red Rock v7 door (11-24) draws $0BD8 in the doorway between two
  ; $0BE4 gates, so the right-neighbor pair ($0171/$0171) no longer matches
  ; ValidDoorTypesExpanded. Key on the doorway Tile16 instead; a Link cell
  ; one tile left of the doorway resolves to the registered cell.
  LDA.w $040A : CMP.w #$0036 : BNE .not_goron_mines
    CPY.w #$0EA0 : BEQ .goron_mines_check_center
    CPY.w #$188E : BNE .goron_mines_check_left
    .goron_mines_check_center
      TYX : LDA.l $7E2000, X : CMP.w #$0BD8 : BNE .not_goron_mines
      JMP FindEntrance
    .goron_mines_check_left
    CPY.w #$0E9E : BEQ .goron_mines_check_left_tile
    CPY.w #$188C : BNE .not_goron_mines
    .goron_mines_check_left_tile
      TYX : LDA.l $7E2002, X : CMP.w #$0BD8 : BNE .not_goron_mines
      INY : INY
      JMP FindEntrance
  .not_goron_mines


  ; OW-01 / Q-OOS-09 W2-02..W2-06 recessed alcove contract:
  ; Wisdom $91 (Ent $81, $7CD), Power $B0 x4 (Ent $03/$05/$0B/$09), Courage $A6
  ; (Ent $0C, $FA7/$FA8), DW Windmill $63 (Ent $33, $FE6/$FE7/$FE8). Each mouth is
  ; a 2-row recess (door face + walkable south mouth). Flat-wall suction is rejected
  ; by the UP-intent gate above; the handlers below only normalize centered X.

  ; Shrine of Power ($B0):
  ; - Cave arches ($FF6/$FF7/$FF8 at Ent $03/$05/$0B): centering directly under
  ;   the dark arch $FF7 places Y on $FF7 and Y+2 on east jamb $FF8 ($00EA/$00E9).
  ;   Accept center-aligned X (low nibble < 8) and resolve to registered Y-2.
  ; - Mid temple ($FD1/$FD2/$FD3 at Ent $09, Pos $0AAA): accept right stair half
  ;   ($0AAC, Y+2=$FD3 $00CB/$00CB, low nibble < 8) and resolve to $0AAA.
  LDA.w $040A : CMP.w #$00B0 : BNE .not_power_center
    LDA.b $00 : CMP.w #$00EA : BNE .power_check_mid
    LDA.b $02 : CMP.w #$00E9 : BNE .power_check_mid
    LDA.b $22 : AND.w #$000F : CMP.w #$0008 : BCS .power_reject
    DEY : DEY
    JMP FindEntrance
    .power_check_mid
    CPY.w #$0AAC : BNE .not_power_center
    LDA.b $00 : CMP.w #$00CB : BNE .not_power_center
    LDA.b $02 : CMP.w #$00CB : BNE .not_power_center
    LDA.b $22 : AND.w #$000F : CMP.w #$0008 : BCS .power_reject
    DEY : DEY
    JMP FindEntrance
    .power_reject
    BRL .no_door
  .not_power_center

  ; OW-01 W2-06 DW Windmill ($63) recessed dual-arch (Ent $33):
  ; Door face $FE6/$FE7/$FE8 at row 6 with walkable mouth $FEB/$FEC on row 7.
  ; Centering under $FE7 puts Y on the dark arch and Y+2 on east jamb $FE8
  ; ($01A4/$01A4). Accept center-aligned X and resolve to the registered left cell.
#OW01_WindmillCenter:
  LDA.w $040A : CMP.w #$0063 : BNE .not_windmill_center
    CPY.w #$0360 : BNE .not_windmill_center
    LDA.b $00 : CMP.w #$01A4 : BNE .not_windmill_center
    LDA.b $02 : CMP.w #$01A4 : BNE .not_windmill_center
    LDA.b $22 : AND.w #$000F : CMP.w #$0008 : BCS .windmill_reject
    DEY : DEY
    JMP FindEntrance
    .windmill_reject
    BRL .no_door
  .not_windmill_center

  ; D4 Zora Temple ($1E) 2-tile-wide recessed doorway ([50..51, 3], $58F):
  ; Vanilla row 7 registers left cell $0164 (cx=50); normalize right alcove cell
  ; $0166 (cx=51) so walking up either half enters with the same follower rules.
  LDA.w $040A : CMP.w #$001E : BNE .not_d4_right
    CPY.w #$0166 : BNE .not_d4_right
    LDY.w #$0164
  .not_d4_right

  ; DW $70 recessed caves ($E19/$E1A, rows 111/114/115): Y is $E19 while Y+2
  ; is east jamb $E1A ($0154/$0155). Allow clean north-facing entry.
  LDA.w $040A : CMP.w #$0070 : BNE .not_dw70_door
    LDA.b $00 : CMP.w #$0154 : BNE .not_dw70_door
    LDA.b $02 : CMP.w #$0155 : BNE .not_dw70_door
    JMP FindEntrance
  .not_dw70_door

  ; SW $80 Old Maku Tree mouth ($CCC/$CCD/$CCE/$CD5 at [7..8, 11..12], row 45 -> Ent $02):
  ; Walking UP into the mouth hits Y=$058E (Y+2=$CCD -> $014B/$015A) or Y=$0590
  ; (right-half center, normalize to $058E). Uses $014B instead of $01EF so
  ; SpecialOverworld_CheckForReturnTrigger never misidentifies the mouth as exit.
  LDA.w $040A : CMP.w #$0080 : BNE .not_sw80_maku
    CPY.w #$058E : BNE .sw80_check_right
      LDA.b $00 : CMP.w #$014B : BNE .not_sw80_maku
      LDA.b $02 : CMP.w #$015A : BNE .not_sw80_maku
      JMP FindEntrance
    .sw80_check_right
    CPY.w #$0590 : BNE .not_sw80_maku
      LDA.b $22 : AND.w #$000F : CMP.w #$0008 : BCS .not_sw80_maku
      DEY : DEY
      JMP FindEntrance
  .not_sw80_maku

  ; OW $18 Korok door tree, dungeon-style door -> Root Nexus (Ent $87, expanded row).
  ; Door Tile16 $0246/$0247 at cells 30..31, row 33 (screen $20, parent $18).
  ; Tree doors carry no ValidDoorTypes pair, so key the cell and the Tile16 pair:
  ; Y=$10BC (left cell) or Y=$10BE (right cell, normalize to the left).
  ; Glade-style tree doors ($2A, $17) stay special-overworld warps
  ; (Overworld/overworld.asm $0EDE29 table).
  LDA.w $040A : CMP.w #$0018 : BNE .not_ow18_root_door
    TYX
    CPX.w #$10BE : BNE .ow18_root_cell
      DEX : DEX
    .ow18_root_cell
    CPX.w #$10BC : BNE .not_ow18_root_door
    LDA.l $7E2000, X : CMP.w #$0246 : BNE .not_ow18_root_door
    LDA.l $7E2002, X : CMP.w #$0247 : BNE .not_ow18_root_door
    TXY
    JMP FindEntrance
  .not_ow18_root_door

  ; D5 Glacia Citadel ($06) arched portal ($0DAC/$0DAD at [10..11, 14], cell $0714 -> Ent $34).
  LDA.w $040A : CMP.w #$0006 : BNE .not_glacia_citadel
    CPY.w #$0714 : BNE .not_glacia_citadel
    LDA.b $00 : CMP.w #$00FE : BNE .not_glacia_citadel
    LDA.b $02 : CMP.w #$00C1 : BNE .not_glacia_citadel
    JMP FindEntrance
  .not_glacia_citadel

  ; The cabin finishes the ship route and is an exit only.
  ; The east boat drop-in (H1-B at cols 43..44, rows 24..25) is now a native
  ; tt=$20 pit hole routed via OverworldHoleTable / Overworld_ResolvePitDestination -> Ent $08.
  LDA.w $040A : CMP.w #$0030 : BNE .not_docks_boat_doors
    CPY.w #$0956 : BEQ .no_door
    CPY.w #$0958 : BEQ .no_door
  .not_docks_boat_doors

  ; Wayward Village ($23) R7 P4 doors: MC cottages ($44, $46) and Stone Civic Hall ($42).
  JSL Wayward_CheckR7Doors_Long : BCS .enter_found

  ; Negative X is the original no-match sentinel. FindEntrance initializes
  ; X from the registered entrance table before using it.
  JSL OverworldDoor_MatchPattern|$800000
  BPL .enter_found

  .no_door
  STZ.w $04B8

  .message_received
  SEP #$30

  RTL

  .enter_found
  JMP FindEntrance
}

if !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1
#Lyra_SemanticEntranceConsumersEnd:
endif

#Overworld_ForbidEntry:
{
  LDA.w $04B8 : BNE .message_received

  INC.w $04B8

  ; MESSAGE 0005
  LDA.w #$0005 : STA.w $1CF0

  SEP #$30

  JML Interface_PrepAndDisplayMessage
}

FindEntrance:
{
  TYA
  STA.b $00

  LDX.w #$0102

  .next_check
  LDA.b $00

  .tile_fail
  DEX
  DEX
  BMI .check_expanded

  CMP.l Overworld_EntranceTileIndex, X : BNE .tile_fail

  LDA.w $040A : CMP.l Overworld_EntranceScreens, X : BNE .next_check

  JSR .CheckFollowerAllowed : BCC +
    BRL Overworld_ForbidEntry
  +

  TXA
  LSR A
  TAX

  SEP #$20
  LDA.l Overworld_Entrance_ID, X
  BRA .commit_entrance_id

  .check_expanded
  LDX.w #$0100

  .next_expanded
  LDA.b $00

  .expanded_tile_fail
  DEX
  DEX
  BMI .no_entrance_found

  CMP.l Overworld_ExpandedEntranceTileIndex, X : BNE .expanded_tile_fail

  LDA.w $040A : CMP.l Overworld_ExpandedEntranceScreens, X : BNE .next_expanded

  ; Expanded rows behave like single-entrance rows (>= $0076) for follower checks.
  PHX
  LDX.w #$0076
  JSR .CheckFollowerAllowed
  PLX
  BCC +
    BRL Overworld_ForbidEntry
  +

  TXA
  LSR A
  TAX

  SEP #$20
  LDA.l Overworld_ExpandedEntranceID, X

  .commit_entrance_id
  JSL OverworldEntrance_GateAllowed : BCC .no_entrance_found ; D3 prison wing + Ganondorf Keep gates
if defined("EON_JABU_QUEST")
  CMP.b #$3D : BNE .not_offering_grotto
  PHA
  LDA.b $8A : CMP.b #$75 : BNE .grotto_allowed
  LDA.l EonJabuQuest : CMP.b #!JabuErrand : BCC .grotto_locked
  CMP.b #!JabuMawOpen+1 : BCC .grotto_allowed
  .grotto_locked
  PLA
  BRL .no_entrance_found
  .grotto_allowed
  PLA
  .not_offering_grotto
endif
if defined("PART00_POLISH_DEFINED")
  JSL Part00_CheckIntroLockedEntrance
  BCC +
    LDA.w $04B8 : BNE .intro_door_locked
      LDA.b #$01 : STA.w $04B8
      LDA.b #$3C : STA.w $012E ; SFX2.$3C locked/error buzz (no follower message)
    .intro_door_locked
    BRA .no_entrance_found
  +
endif
  PHA
if defined("ENABLE_HORSE_FORM")
if !ENABLE_HORSE_FORM == 1
  LDA.w $02B2 : CMP.b #$09 : BNE +
    JSL HorseForm_SilentDismount
  +
endif
endif
  PLA
  STA.w $010E

  STZ.b $4D : STZ.b $46

  LDA.b #$0F : STA.b $10

  LDA.b #$06 : STA.w $010C

  STZ.b $11 : STZ.b $B0

  .no_entrance_found
  SEP #$30

  RTL

  ; Checks whether follower state permits entering (X = word offset, M=16 X=16).
  ; Returns Carry clear if allowed, Carry set if entry must be forbidden.
  .CheckFollowerAllowed
  LDA.l $7EF3D3 : AND.w #$00FF : BNE .follower_ok

  LDA.w $02DA : AND.w #$00FF : CMP.w #$0001 : BEQ .follower_deny

  LDA.l $7EF3CC : AND.w #$00FF : BEQ .follower_ok

  ; FOLLOWER 04 (Old Man) / 05 / 0E / 01
  CMP.w #$04 : BEQ .follower_ok
  CMP.w #$05 : BEQ .follower_ok
  CMP.w #$0E : BEQ .follower_ok
  CMP.w #$01 : BEQ .follower_ok

  ; FOLLOWER 07 / 08 (single-entrance gate for rows >= $0076)
  CMP.w #$07 : BEQ .check_single_entrance
  CMP.w #$08 : BNE .follower_deny

  .check_single_entrance
  CPX.w #$0076 : BCC .follower_deny

  .follower_ok
  CLC
  RTS

  .follower_deny
  SEC
  RTS
}

; Expanded overworld entrance overflow (rows 129..255; total capacity 256 alongside
; the 129 vanilla editor-owned rows at $1B:B96F/$1B:BA71/$1B:BB73). $FFFF tile index
; indicates an unused slot. Allocated in Bank $5E ($5E:8000-$5E:82FF).
; Conditional-init preserves Yaze edits once OOSX is present or $5E:8000 is populated.
!OOSX_EntNeedsInit = 0
if read4($68A000) != $58534F4F
  if read2($5E8000) == $0000
    !OOSX_EntNeedsInit #= 1
  elseif read2($5E8000) == $FFFF
    !OOSX_EntNeedsInit #= 1
  endif
endif
if !OOSX_EntNeedsInit == 1
  pushpc
  org $5E8000
  Overworld_ExpandedEntrances_Start:
  Overworld_ExpandedEntranceScreens:
    ; DW $63 Windmill dual-arch companion cells alongside vanilla row 41 ($035E):
    ; Y=$035C (checks Y+2=FE6), Y=$0360 (checks Y+2=FE8), Y=$0362 (checks Y+2=FE9) -> Ent $33.
    ; OW $18 Korok door tree ($0246/$0247 at area cells 30..31, row 33; screen $20)
    ; -> Ent $87 -> shallow Root Nexus room $0135 (Act I Gust Jar route; exit $49
    ; returns here). Dungeon-style tree door: the Root Nexus door check in
    ; Overworld_UseEntrance routes the cell here. Replaces the OW $22 burrow
    ; (scawful 2026-11-30: potion shop moves to $22).
    ; OW $90 Sea Zora temple gate (tile16 (15,6), index $031E) -> Ent $88 -> Zora hall room $0145.
    ; Fishing village $A1 hut door (wide $A0 x39 y17, cell $08CE) -> Ent $47
    ; (room $106 bottom-left house; no exit row, so leaving uses the cached
    ; OW position). Entered by the village door case in Overworld_UseEntrance.
    ; Slot #6 ($FFFF) reserved margin for Act III OW $84 Loomi Temple (Ent $89).
    ; Slot #7: Lyra Ship $AD upper cabin doorway (tile16 (15,21), cell $0A9E)
    ; -> Ent $8A -> Captain's Cabin room $0126 (OOSX Exit row $50 returns to $AD).
    ; Slot #8: Royal Garrison $83/$8B Gatehouse Arch (tile16 (15..16,33), cell $109E)
    ; -> Ent $8B -> Wind-Bell Gallery room $0147 (OOSX Exit row $51 returns to $83/$8B).
    dw $0063, $0063, $0063, $0018, $0090, $00A0, $FFFF, $00AD, $0083
    fillbyte $FF : fill 238
  assert pc() == $5E8100, "Overworld_ExpandedEntranceScreens must end at $5E8100"
  Overworld_ExpandedEntranceTileIndex:
    dw $035C, $0360, $0362, $10BC, $031E, $08CE, $FFFF, $0A9E, $109E
    fillbyte $FF : fill 238
  assert pc() == $5E8200, "Overworld_ExpandedEntranceTileIndex must end at $5E8200"
  Overworld_ExpandedEntranceID:
    db $33, $33, $33, $87, $88, $47, $FF, $8A, $8B
    fillbyte $FF : fill 247
  assert pc() == $5E8300, "Overworld_ExpandedEntranceID must end at $5E8300"
  Overworld_ExpandedEntrances_End:
  pullpc
else
  Overworld_ExpandedEntrances_Start     = $5E8000
  Overworld_ExpandedEntranceScreens     = $5E8000
  Overworld_ExpandedEntranceTileIndex   = $5E8100
  Overworld_ExpandedEntranceID          = $5E8200
  Overworld_ExpandedEntrances_End       = $5E8300
  ; Conditional slot #7 init for pre-OOSX base ROMs whose $5E:8000 already holds
  ; slots 0..5. Skips once OOSX header is sealed so Yaze edits stay preserved.
  if read4($68A000) != $58534F4F && read2($5E800E) == $FFFF && read2($5E810E) == $FFFF && read1($5E8207) == $FF
    pushpc
    org $5E800E : dw $00AD
    org $5E810E : dw $0A9E
    org $5E8207 : db $8A
    pullpc
  endif
  ; Conditional slot #8 init for pre-OOSX base ROMs: Royal Garrison $83/$8B Gatehouse Arch -> Ent $8B.
  if read4($68A000) != $58534F4F && read2($5E8010) == $FFFF && read2($5E8110) == $FFFF && read1($5E8208) == $FF
    pushpc
    org $5E8010 : dw $0083
    org $5E8110 : dw $109E
    org $5E8208 : db $8B
    pullpc
  endif
endif

; Expanded Entrance $8A: Lyra Ship ($AD) upper cabin door -> Captain's Cabin ($0126).
; Single-screen SW quadrant (layout=0, S6 south exit door at (14,58), blockset=3,
; music=$12). Conditional-init yields immediately once Yaze saves Ent $8A in base ROM.
if read2($0F8114) == $0000 && read2($0F9E14) == $FFFF
  pushpc
  org $0F8114 : dw $0126                                 ; Room ($0F:8000 + $8A*2)
  org $0F8650 : db $25, $24, $25, $25, $0C, $0C, $0C, $0D ; ScrollEdge ($0F:8200 + $8A*8)
  org $0F8B14 : dw $0C00                                 ; XScroll ($0F:8A00 + $8A*2)
  org $0F8D14 : dw $2510                                 ; YScroll ($0F:8C00 + $8A*2)
  org $0F8F14 : dw $25D8                                 ; YPos ($0F:8E00 + $8A*2)
  org $0F9114 : dw $0C78                                 ; XPos ($0F:9000 + $8A*2)
  org $0F9314 : dw $0187                                 ; CamY ($0F:9200 + $8A*2)
  org $0F9514 : dw $007F                                 ; CamX ($0F:9400 + $8A*2)
  org $0F968A : db $03                                   ; Blockset ($0F:9600 + $8A)
  org $0F978A : db $00                                   ; Floor ($0F:9700 + $8A)
  org $0F988A : db $FF                                   ; Dungeon ($0F:9800 + $8A)
  org $0F998A : db $01                                   ; Door ($0F:9900 + $8A)
  org $0F9A8A : db $00                                   ; LadderBG ($0F:9A00 + $8A)
  org $0F9B8A : db $00                                   ; Scrolling ($0F:9B00 + $8A)
  org $0F9C8A : db $02                                   ; ScrollQuad ($0F:9C00 + $8A)
  org $0F9E14 : dw $0000                                 ; Exit ($0F:9D00 + $8A*2)
  org $0F9F8A : db $12                                   ; Music ($0F:9F00 + $8A)
  org $0FA08A : db $00                                   ; Extra ($0F:A000 + $8A)
  pullpc
endif

; Expanded Entrance $8B: Royal Garrison ($83/$8B) Gatehouse Arch -> Wind-Bell Gallery ($0147).
; Single-screen NW quadrant (layout=0, S0 south exit door at (14,26), N0 shutter to $0148,
; blockset=3, dungeon_id=$26, music=$14). Conditional-init yields once Yaze saves Ent $8B.
if read2($0F8116) == $0000 && read2($0F9E16) == $FFFF
  pushpc
  org $0F8116 : dw $0147                                 ; Room ($0F:8000 + $8B*2)
  org $0F8658 : db $28, $28, $28, $29, $0E, $0E, $0E, $0F ; ScrollEdge ($0F:8200 + $8B*8, NW quad [R,R,R,R+1])
  org $0F8B16 : dw $0E00                                 ; XScroll ($0F:8A00 + $8B*2)
  org $0F8D16 : dw $2810                                 ; YScroll ($0F:8C00 + $8B*2)
  org $0F8F16 : dw $28D8                                 ; YPos ($0F:8E00 + $8B*2)
  org $0F9116 : dw $0E78                                 ; XPos ($0F:9000 + $8B*2)
  org $0F9316 : dw $0087                                 ; CamY ($0F:9200 + $8B*2)
  org $0F9516 : dw $007F                                 ; CamX ($0F:9400 + $8B*2)
  org $0F968B : db $03                                   ; Blockset ($0F:9600 + $8B)
  org $0F978B : db $00                                   ; Floor ($0F:9700 + $8B)
  org $0F988B : db $26                                   ; Dungeon ($0F:9800 + $8B = Hyrule Garrison Armory)
  org $0F998B : db $01                                   ; Door ($0F:9900 + $8B = walk up from south door)
  org $0F9A8B : db $00                                   ; LadderBG ($0F:9A00 + $8B)
  org $0F9B8B : db $00                                   ; Scrolling ($0F:9B00 + $8B)
  org $0F9C8B : db $00                                   ; ScrollQuad ($0F:9C00 + $8B = NW quad)
  org $0F9E16 : dw $0000                                 ; Exit ($0F:9D00 + $8B*2)
  org $0F9F8B : db $14                                   ; Music ($0F:9F00 + $8B)
  org $0FA08B : db $00                                   ; Extra ($0F:A000 + $8B)
  pullpc
endif

; Expanded Entrance $89: OW $84 Loomi Temple door (tile16 (15..16,7), cell $039E)
; -> Loomi Temple room $0129 (Elder Gentari: Tempest Harp + Roc's Cape Lv2).
; Single-screen NW quadrant (layout=0, south door at (14,26)); OOSX Exit row $52
; returns to $84. Only once $0129 exists (OOSR v1 header ptr $22:8252 != 0), so a
; base ROM without the room keeps the door inert. Expanded slot #6 holds the cell.
; Conditional-init yields once Yaze saves Ent $89 / slot #6 in the base ROM.
if read2($228252) != $0000
  if read4($68A000) != $58534F4F && read2($5E800C) == $FFFF && read2($5E810C) == $FFFF && read1($5E8206) == $FF
    pushpc
    org $5E800C : dw $0084                               ; slot #6 screen
    org $5E810C : dw $039E                               ; slot #6 cell (left door half)
    org $5E8206 : db $89                                 ; slot #6 -> Ent $89
    pullpc
  endif
  if read2($0F8112) == $0000 && read2($0F9E12) == $FFFF
    pushpc
    org $0F8112 : dw $0129                               ; Room ($0F:8000 + $89*2)
    org $0F8648 : db $24, $24, $24, $25, $12, $12, $12, $13 ; ScrollEdge ($0F:8200 + $89*8, NW quad)
    org $0F8B12 : dw $1200                               ; XScroll ($0F:8A00 + $89*2)
    org $0F8D12 : dw $2410                               ; YScroll ($0F:8C00 + $89*2)
    org $0F8F12 : dw $24D8                               ; YPos ($0F:8E00 + $89*2)
    org $0F9112 : dw $1278                               ; XPos ($0F:9000 + $89*2)
    org $0F9312 : dw $0087                               ; CamY ($0F:9200 + $89*2)
    org $0F9512 : dw $007F                               ; CamX ($0F:9400 + $89*2)
    org $0F9689 : db read1($220000|(read2($228252)+2)) ; Blockset ($0F:9600 + $89) = $0129 header byte 2
    org $0F9789 : db $00                                 ; Floor ($0F:9700 + $89)
    org $0F9889 : db $FF                                 ; Dungeon ($0F:9800 + $89 = none)
    org $0F9989 : db $01                                 ; Door ($0F:9900 + $89 = walk up from south door)
    org $0F9A89 : db $00                                 ; LadderBG ($0F:9A00 + $89)
    org $0F9B89 : db $00                                 ; Scrolling ($0F:9B00 + $89)
    org $0F9C89 : db $00                                 ; ScrollQuad ($0F:9C00 + $89 = NW quad)
    org $0F9E12 : dw $0000                               ; Exit ($0F:9D00 + $89*2)
    org $0F9F89 : db $1B                                 ; Music ($0F:9F00 + $89, Wind Tribe temple)
    org $0FA089 : db $00                                 ; Extra ($0F:A000 + $89)
    pullpc
  endif
endif

; Abyss Volcanic Cave System ($2A, ExtendedDungeonKeys $7EF470): fix legacy
; Turtle Rock ($18), Hyrule Castle ($08), and Ice Palace ($16) dungeon_id bytes
; on Ent $18/$19/$24/$2D -> $2A. Conditional-init yields automatically once Yaze
; saves $2A into the base ROM.
if read1($0F9818) == $18
  pushpc : org $0F9818 : db $2A : pullpc ; Ent $18 ($0023)
endif
if read1($0F9819) == $18
  pushpc : org $0F9819 : db $2A : pullpc ; Ent $19 ($0024)
endif
if read1($0F9824) == $08
  pushpc : org $0F9824 : db $2A : pullpc ; Ent $24 ($0015)
endif
if read1($0F982D) == $16
  pushpc : org $0F982D : db $2A : pullpc ; Ent $2D ($0014)
endif

; OverworldDoor_FindOpenStyle, OverworldDoorStyles, and OverworldDoor_ExitOpen
; live in Overworld/village_bar_exit.asm (Bank $2B) to preserve Bank $34 headroom.

pushpc
assert read4($02EEF7) == $9F0DA4A9 && read3($02EEFB) == $7E2000, "Exit open-door draw $02EEF7 moved"
assert read4($02EF1A) == $7E20029F && read3($02EF26) == $06969C, "Exit open-door return sites moved"
org $02EEF7 ; @hook module=Overworld name=OverworldDoor_ExitOpen kind=jml target=OverworldDoor_ExitOpen expected_m=16 expected_x=16 protected_size=7
  JML OverworldDoor_ExitOpen : NOP #3
assert pc() == $02EEFE

; Overworld_DrawWoodenDoor (snitch door) opens with the same house halves.
assert read3($1BC954) == $0DA4A9 && read3($1BC95B) == $0DA6A9, "Overworld_DrawWoodenDoor open halves moved"
org $1BC955 ; @hook module=Overworld name=OverworldDoor_WoodenOpenL kind=patch expected_m=16 expected_x=16 protected_size=2
  dw $0126
org $1BC95C ; @hook module=Overworld name=OverworldDoor_WoodenOpenR kind=patch expected_m=16 expected_x=16 protected_size=2
  dw $01A9
pullpc


; $DB8BF-$DB916 - chr types indicating door entrances

; Entry zero is the final comparison on a legacy miss. Keep all later
; (low, high) pairs sorted lexicographically for the bounded matcher.
ValidDoorTypesExpanded_low:
  dw $00FE, $00C5, $00C5, $00E2, $00E9, $00EA, $00F5, $00FE
  dw $00FE, $00FE, $00FE, $00FE, $00FE, $0100, $0103, $010B
  dw $0112, $0112, $0113, $0114, $0114, $0115, $0119, $011A
  dw $011B, $0128, $0131, $0139, $013B, $013F, $0143, $0149
  dw $014C, $0156, $0156, $015E, $0161, $0163, $0167, $016D
  dw $0172, $0172, $0172, $0173, $0173, $0174, $0175, $0175
  dw $0177, $0177, $01A4, $01C6, $01EF, $01EF
ValidDoorTypesExpanded_high:
  dw $014A, $00C4, $00C5, $00EE, $00EA, $00EB, $00F5, $0113
  dw $0114, $0123, $0146, $014F, $01BD, $0101, $0174, $0109
  dw $0112, $0173, $0152, $00FE, $0115, $0114, $0118, $011B
  dw $011A, $014E, $0131, $0138, $013A, $0137, $0161, $0149
  dw $0155, $0155, $0157, $0131, $0121, $0163, $0051, $017A
  dw $0164, $0171, $0174, $0118, $0172, $0174, $0117, $0174
  dw $0155, $0167, $01A4, $01C6, $0128, $01EB
ValidDoorTypesExpanded_end:

assert ValidDoorTypesExpanded_high-ValidDoorTypesExpanded_low == $6C
assert ValidDoorTypesExpanded_end-ValidDoorTypesExpanded_high == $6C

pushpc

; $DB8BF (0x2C entries, 2 bytes each) - valid map8 (CHR) values for entrances (left side)
; $DB917 (0x2C entries, 2 bytes each) - valid map8 (CHR) values for entrances (right side)

; $DB8BF-$DB916 - chr types indicating door entrances
org $1BB8BF
ValidDoorTypes_low:
 dw $00FE, $00C5, $00FE, $0114 ; 00: ???, House Door, ???, ???
 dw $0115, $0175, $0156, $00F5 ; 01:
 dw $00E2, $01EF, $0119, $00FE ; 02: ???, ???, ???, Desert Door
 dw $0172, $0177, $013F, $0172 ; 03:
 dw $0112, $0161, $0172, $014C ; 04: ???, ???, Dam Door, ???
 dw $0156, $01EF, $00FE, $00FE ; 05:
 dw $00FE, $010B, $0173, $0143 ; 06: ???, ???, ???, Tower of Hera
 dw $0149, $0175, $0103, $0100 ; 07:
 dw $01C6, $015E, $0167, $0128 ; 08: Waterfall, ???, ???, ???
 dw $0131, $0112, $016D, $0163 ; 09:
 dw $0173, $00FE, $0113, $0177 ; 10:



ValidDoorTypes_high:
 dw $014A, $00C4, $014F, $0115 ; ???, House Door, ???, ???
 dw $0114, $0174, $0155, $00F5 ; 01:
 dw $00EE, $01EB, $0118, $0146 ; ???, ???, ???, Desert Door
 dw $0171, $0155, $0137, $0174 ; 03:
 dw $0173, $0121, $0164, $0155 ; ???, ???, Dam Door, ???
 dw $0157, $0128, $0114, $0123 ; 05:
 dw $0113, $0109, $0118, $0161 ; ???, ???, ???, Tower of Hera
 dw $0149, $0117, $0174, $0101 ; 07:
 dw $01C6, $0131, $0051, $014E ; Waterfall, ???, ???, ???
 dw $0131, $0112, $017A, $0163 ; 09:
 dw $0172, $01BD, $0152, $0167 ; 10:

pullpc


; 0x00 - OW
; 0x01 - OW 32 - Link's House
; 0x02 - SW 80 - Hall of Secrets (Old Maku Tree Mouth)
; 0x03 - OW 4B - Shrine of Power
; 0x04 - OW
; 0x05 - OW 4B - Shrine of Power
; 0x06 - OW 15 - Mountain to Witch Shop Cave Start
; 0x07 - OW 0D - Mountain to Witch Shop Cave End
; 0x08 - OW XX - Available
; 0x09 - OW 4B - Shrine of Power
; 0x0A - OW 0B - Kalyxo Castle Secret Courtyard
; 0x0B - OW 4B - Shrine of Power
; 0x0C - OW 50 - Shrine of Courage
; 0x0D - OW 18 - Mushroom House
; 0x0E - OW 18 - Old Woman House
; 0x0F - OW
; 0x10 - OW
; 0x11 - OW 0B - 1/2 Magic Cave
; 0x12 - OW 02 - Hall of Secrets Pyramid Route
; 0x13 - OW 15 - Deluxe Fairy Fountain Pond
; 0x14 - OW 15 - Deluxe Fairy Fountain Start
; 0x15 - OW 2F - Tail Palace
; 0x16 - OW 07 - Snow Mountain Cave East Peak
; 0x17 - OW 05 - Snow Mountain Cave to the East Peak
; 0x18 - OW 40 - Master Sword Cave
; 0x19 - OW 40 - Master Sword Cave
; 0x1A - OW 32 - Beach Cave Route
; 0x1B - OW    - Beach Cave End
; 0x1C - OW 33 - Beach Cave Intro
; 0x1D - OW
; 0x1E - OW 0D - Snow Mountain Cave Start
; 0x1F - OW 05 - Snow Mountain Cave Portal
; 0x20 - OW 0D - Snow Mountain Cave End
; 0x21 - OW 25 - Kalyxo Field Cave Start
; 0x22 - OW 25 - Kalyxo Field Cave River
; 0x23 - OW 25 - Kalyxo Field Cave End
; 0x24 - OW 46 - Final Boss Route
; 0x25 - OW 1E - Zora Temple
; 0x26 - OW 10 - Mushroom Grotto
; 0x27 - OW 36 - Goron Mines
; 0x28 - OW 0B - Kalyxo Castle West Entrance
; 0x29 - OW XX - Available
; 0x2A - OW 0B - Kalyxo Castle Basement Route
; 0x2B - OW 0B - Kalyxo Castle Main Entrance
; 0x2C - OW 18 - Toadstool Woods Log Cave
; 0x2D - OW 40 - Master Sword Cave
; 0x2E - OW 2D - Tail Palace Cave Route Start
; 0x2F - OW 2E - Tail Palace Cave Route End
; 0x30 - OW 07 - Snow Mountain East Peak To West Peak
; 0x31 - OW 04 - Snow Mountain West Peak To East Peak
; 0x32 - OW 0B - Kalyxo Castle Prison Entrance
; 0x33 - OW 63 - Shrine of Wisdom
; 0x34 - OW 06 - Glacia Estate
; 0x35 - OW 38 - Dragon Ship
; 0x36 - OW
; 0x37 - OW 5E - Fortress of Secrets
; 0x38 - OW 11 - Healing Fairy Cave (Exit)
; 0x39 - OW
; 0x3A - OW 1D - Deluxe Fairy Fountain East
; 0x3B - OW 1D - Deluxe Fairy Fountain South
; 0x3C - OW
; 0x3D - OW
; 0x3E - OW 00 - Ranch Shed
; 0x3F - OW 00 - Ocarina Girls House
; 0x40 - OW 23 - Sick Boys House
; 0x41 - OW
; 0x42 - OW 23 - Village Tavern
; 0x43 - OW
; 0x44 - OW 23 - Village House
; 0x45 - OW 1E - Zora Princess House
; 0x46 - OW 23 - Village Shop
; 0x47 - OW A0 - Fishing Village Hut ($A1 hut, room $106 bottom-left)
; 0x48 - OW
; 0x49 - OW 23 - Village Library
; 0x4A - OW
; 0x4B - OW 00 - Chicken House
; 0x4C - OW 0D - Witch Shop
; 0x4D - OW
; 0x4E - OW 1E - Zora Temple Waterfall
; 0x4F - OW 43 - Lava Cave Start
; 0x50 - OW 0E - Cave of Secrets
; 0x51 - OW 15 - Rock Heart Piece Cave
; 0x52 - OW 43 - Lava Cave End
; 0x53 - OW
; 0x54 - OW
; 0x55 - OW
; 0x56 - OW
; 0x57 - OW
; 0x58 - OW
; 0x59 - OW 18 - Archery Minigame (SW Log Cabin, Toadstool Woods)
; 0x5A - OW
; 0x5B - OW 0F - Hidden Grave
; 0x5C - OW 0F - Graveyard Waterfall
; 0x5D - OW 0E - Graveyard Church (Room $011A)
; 0x5E - OW
; 0x5F - OW 36 - Mines Shed
; 0x60 - OW 0A - West Hotel
; 0x61 - OW 23 - Village Mayors House
; 0x62 - OW
; 0x63 - OW
; 0x64 - OW 22 - Smiths House
; 0x65 - OW Fortune Teller
; 0x66 - OW Fortune Teller
; 0x67 - OW AB - Chest Hut (Lyra Sea, Room $0118)
; 0x68 - OW 18 - Bonzai House
; 0x69 - OW
; 0x6A - OW
; 0x6B - OW 2D - Happy Mask Salesman Shop
; 0x6C - OW
; 0x6D - OW
; 0x6E - OW
; 0x6F - OW
; 0x70 - OW
; 0x71 - OW
; 0x72 - OW
; 0x73 - OW
; 0x74 - OW
; 0x75 - OW
; 0x76 - OW
; 0x77 - OW
; 0x78 - OW
; 0x79 - OW
; 0x7A - OW
; 0x7B - OW
; 0x7C - OW
; 0x7D - OW
; 0x7E - OW
; 0x7F - OW
; 0x80 - OW

pushpc
org $6DD780 ; @manifest-org-bank=$6D
; Input: M=16, X=16, Y=entrance cell offset ($7E2000 index).
; Wayward Village ($23) R24 Minish Cap buildings use custom stone/timber arch
; lintels above the standard $00FB/$00FC -> $0126/$01A9 house door pair, so the
; arch row does not carry vanilla $00C4/$00C5 ValidDoorTypesExpanded words.
; Match any Wayward arch cell directly above an opened house door pair
; ($0126/$01A9 at Y+$80/Y+$82, or right-half Y+$7E/Y+$80 normalizing Y-=2).
; Output: C=1 if matched; C=0 otherwise (preserves Y).
Wayward_OpenDoorPairs:
  dw $0B06, $0BD4
  dw $0126, $01A9
Wayward_OpenDoorPairs_end:

Wayward_CheckR7Doors_Long:
{
  LDA.l $7E040A : CMP.w #$0023 : BNE .miss
  CPY.w #$1F7E : BCS .miss
  TYX
  LDA.l $7E2080, X : PHA
  LDX.w #Wayward_OpenDoorPairs_end-Wayward_OpenDoorPairs-4
.loop
  LDA 1, S
  CMP.l Wayward_OpenDoorPairs+0, X : BEQ .chk_r
  CMP.l Wayward_OpenDoorPairs+2, X : BEQ .chk_l
.next
  DEX #4 : BPL .loop
.miss_pla
  PLA
.miss
  CLC : RTL
.chk_r
  TYA : AND.w #$007E : CMP.w #$007E : BEQ .miss_pla
  LDA.l Wayward_OpenDoorPairs+2, X : PHX : TYX : CMP.l $7E2082, X : BEQ .match_r
  PLX : BRA .next
.match_r
  PLX : PLA : SEC : RTL
.chk_l
  TYA : AND.w #$007E : BEQ .miss_pla
  LDA.l Wayward_OpenDoorPairs+0, X : PHX : TYX : CMP.l $7E207E, X : BEQ .match_l
  PLX : BRA .next
.match_l
  PLX : PLA : DEY : DEY : SEC : RTL
}
assert pc() <= $6DD800, "Wayward_CheckR7Doors_Long exceeded Bank $6D slice ($6DD780-$6DD7FF)"
pullpc
