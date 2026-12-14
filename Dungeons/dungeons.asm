; Dungeons
!GBC_DUNGEON_MECH_DEFINED    = 1
!GBC_DUNGEON_MECH_NMI_UPLOAD = 1

  incsrc "Dungeons/d4_water_control.asm"
  incsrc "Dungeons/d4_living_water.asm"

incsrc "Dungeons/keyblock.asm"
print  "End of keyblock.asm               ", pc

; Pendant from chest position
org $098823 : LDY.b #$68

; Disable hardcoded sanctuary song
org $028BE7 : NOP #2 ; @hook module=Dungeons name=Sanctuary_Song_Disable kind=patch expected_m=8 expected_x=8

; Fixed color fade-in effect for bed cutscene
; NOTE: This only runs when GameState=0 and specific flag not set (Link's intro)
; Vanilla values restored - previously incorrectly set to all zeros
; Module06_UnderworldLoad bed cutscene block at $028364
org $028364 ; @hook module=Dungeons name=BedCutscene_ColorFix kind=patch expected_m=8 expected_x=8
{
  ; Fixed color for bed cutscene (vanilla values)
  LDA.b #$30 : STA.b $9C   ; COLDATA R component
  LDA.b #$50 : STA.b $9D   ; COLDATA G component
  LDA.b #$80 : STA.b $9E   ; COLDATA B component
  LDA.b #$00
  STA.l $7EC005
  STA.l $7EC006

  JSL $079A2C ; Link_TuckIntoBed
}

incsrc "Dungeons/enemy_damage.asm"
print  "End of enemy_damage.asm           ", pc

incsrc "Dungeons/house_walls.asm"

; Use of Bank 0x2C begins
incsrc "Dungeons/Objects/object_handler.asm"
print  "End of object_handler.asm         ", pc

; Fortress of Secrets (D9) Color Floor & GBC Minecart mechanics (Bank $2A tail, 0 B in Bank $2C)
!FORTRESS_D9_MECHANICS_DEFINED = 1
pushpc
org $2AF820 ; @manifest-org-bank=$2A
incsrc "Dungeons/fortress_d9_mechanics.asm"
print "End of Fortress D9 Mechanics ($2A) ", pc
assert pc() <= $2AFB00, "Dungeons/fortress_d9_mechanics.asm exceeded Bank $2A slice ($2AF820-$2AFAFF)"
pullpc

; Tag: Holes8
incsrc "Dungeons/together_warp_tag.asm"

; Custom Tag: Holes7
; Minish Tag: Holes5
incsrc "Dungeons/custom_tag.asm"

; Tag: Holes0
incsrc "Dungeons/floor_puzzle.asm"
print  "End of floor_puzzle.asm           ", pc

; Room-state bit (stays solved)
incsrc "Dungeons/room_state.asm"
print  "End of room_state.asm             ", pc

; Crumble Floor Tag: Holes3
incsrc "Dungeons/crumblefloor_tag.asm"

; Hot Floor: tile type $DE (fixed bank $07 slot)
incsrc "Dungeons/hot_floor.asm"

pushpc

incsrc "Dungeons/spike_subtype.asm"

incsrc "Dungeons/attract_scenes.asm"
print  "End of attract_scenes.asm         ", pc

incsrc "Collision/custom_collision.asm"
; water_collision.asm moved to Bank $2C after main dungeon code

incsrc "Collision/CollisionTablesExpanded.asm"
incsrc "Collision/GlobalCollisionTables.asm"

pullpc ; Bank 0x33

TransferDungeonMapGfx:
{
  REP #$20
  LDX #$80 : STX $2100
  LDX #$80 : STX $2115
  LDA #$5000 : STA $2116 ; Destination of the DMA in VRAM
  LDA #$1801 : STA $4300 ; DMA Transfer Mode and destination register
  LDA.w #MapGfx     : STA $4302
  LDX.b #MapGfx>>16 : STX $4304
  LDA #$2000 : STA $4305
  LDX #$01 : STX $420B
  SEP #$30
  LDA.b $13 : STA.w $2100 ; Restore mirrored INIDISP instead of forcing screen on

  LDA.b #$09 : STA.b $14
  RTL

  MapGfx:
    incbin dungeon_maps.bin
}

pushpc
org $0288FF ; @hook module=Dungeons
JSL CheckForTingleMaps : NOP
pullpc

CheckForTingleMaps:
{
  LDA.w $040C : CMP.b #$0C : BEQ .check_mush
                CMP.b #$0A : BEQ .check_tail
                CMP.b #$10 : BEQ .check_castle
                CMP.b #$16 : BEQ .check_zora
                CMP.b #$12 : BEQ .check_glacia
                CMP.b #$0E : BEQ .check_goron
                CMP.b #$18 : BEQ .check_ship
                CMP.b #$1A : BEQ .check_fortress
                JMP +
  .check_mush
    LDA.l TingleMaps : AND.b #$01 : BEQ +
      JMP ++
  .check_tail
    LDA.l TingleMaps : AND.b #$02 : BEQ +
      JMP ++
  .check_castle
    LDA.l TingleMaps : AND.b #$04 : BEQ +
      JMP ++
  .check_zora
    LDA.l TingleMaps : AND.b #$08 : BEQ +
      JMP ++
  .check_glacia
    LDA.l TingleMaps : AND.b #$10 : BEQ +
      JMP ++
  .check_goron
    LDA.l TingleMaps : AND.b #$20 : BEQ +
      JMP ++
  .check_ship
    LDA.l TingleMaps : AND.b #$40 : BEQ +
      JMP ++
  .check_fortress
    ; Fortress of Secrets ($040C == $1A) map is sold by GBC Tingle in Eon Abyss
    ; and gated strictly on TingleMaps ($7EF396) bit $80 (Z=1 blocks map).
    LDA.l TingleMaps : AND.b #$80 : BEQ .no_map
  ++
  LDA.b #$01 : RTL
  +
  LDA.w $040C : CMP.b #$1C : BCS .no_map
    LDA.b #$01 : RTL
  .no_map
  LDA.b #$00 : RTL
}

incsrc "Dungeons/generated/water_gate_runtime_tables.asm"
incsrc "Dungeons/generated/water_fill_table.asm"

WaterGate_SelectOverlayPointer:
{
  ; Called from RoomTag_WaterGate ($01CBAC). Returns:
  ;   A   = 16-bit pointer to room-authored overlay data list
  ;   $B9 = bank byte in ROM-mirrored space ($80+)
  PHX
  PHP
  SEP #$30
  LDA.b #(WaterOverlayData_Empty>>16)|$80
  STA.b $B9

  LDX.b #$00
  .search
    LDA.l WaterOverlayRoomTable, X
    CMP.b #$FF : BEQ .default
    CMP.b $A0  : BEQ .found
    INX : INX : INX
    BRA .search

  .found
    INX
    REP #$20
    LDA.l WaterOverlayRoomTable, X
    BRA .done

  .default
  REP #$20
  LDA.w #WaterOverlayData_Empty

  .done
  PLP
  PLX
  RTL
}

; Water collision system - placed in Bank $2C after main dungeon code
incsrc "Collision/water_collision.asm"

incsrc "Dungeons/sky_d8_award.asm"
print  "End of sky_d8_award.asm           ", pc
incsrc "Dungeons/d7_farore_rescue.asm"

incsrc "Dungeons/sky_d8_eighth_essence.asm"
incsrc "Dungeons/d7_cove_ship.asm"
print  "End of d7_farore_rescue.asm       ", pc

incsrc "Dungeons/attract_royal_graphics.asm"
print "End of attract_royal_graphics.asm  ", pc

incsrc "Dungeons/sky_tower_graphics.asm"

if !ENABLE_SKY_ROOM_SKY == 1
incsrc "Dungeons/sky_room_sky.asm"
print "End of sky_room_sky.asm           ", pc
endif

incsrc "Dungeons/sky_pit_damage.asm"

incsrc "Dungeons/wall_profile_selector.asm"

; Shrine of Power ($73-$76, $83-$86) Capcom CaveOfFlames1 lava owns bank $69 ($698800..$698FFF); 0 B in $2C/$2B/$5D.
ShrinePowerLava_Bank2C_Before = pc()
incsrc "Dungeons/shrine_power_lava.asm"
assert pc() == ShrinePowerLava_Bank2C_Before, "shrine_power_lava consumed bank $2C"

incsrc "Dungeons/abyss_gbc_interiors.asm"

AbyssGbcSpr_Bank2C_Before = pc()
incsrc "Dungeons/abyss_gbc_sprites.asm"
assert pc() == AbyssGbcSpr_Bank2C_Before, "abyss_gbc_sprites consumed bank $2C"

; Door surrounds own bank $5E. This include must not move the bank $2C cursor.
DoorSurrounds_Bank2C_Before = pc()
incsrc "Dungeons/door_surrounds.asm"
assert pc() == DoorSurrounds_Bank2C_Before, "door surrounds consumed bank $2C"

; Ship ($C3) Somaria Boss-Key plate owns bank $62 ($62C000..$62FFFF); 0 B in $2C/$2B.
ShipC3_Bank2C_Before = pc()
incsrc "Dungeons/d7_crows_nest.asm"
incsrc "Dungeons/ship_c3_somaria_chest.asm"
assert pc() == ShipC3_Bank2C_Before, "ship_c3_somaria_chest consumed bank $2C"

incsrc "Dungeons/expanded_rooms.asm"
incsrc "Dungeons/deku_village_foyer.asm"
JabuWater_Bank2C_Before = pc()
incsrc "Dungeons/jabu_water_control.asm"
assert pc() == JabuWater_Bank2C_Before, "jabu_water_control consumed bank $2C"

; GBC Dungeon Mechanics (currents, switch-bridges, expanded RoomState) owns Bank $62 ($629800..$62A7FF); 0 B in $2C/$2B.
GbcMech_Bank2C_Before = pc()
incsrc "Dungeons/gbc_dungeon_mechanics.asm"
assert pc() == GbcMech_Bank2C_Before, "gbc_dungeon_mechanics consumed bank $2C"

; D3 Kalyxo Castle prison sequence owns bank $73 tail ($73E000..$73FFFF); 0 B in $2C.
D3Prison_Bank2C_Before = pc()
incsrc "Dungeons/d3_prison.asm"
assert pc() == D3Prison_Bank2C_Before, "d3_prison consumed bank $2C"

; D8 Mirror Shield Color-Math & Light-Beam Engine (MECH-07) owns bank $70 ($70C000..$70DFFF); 0 B in $2C/$2B.
MirrorShieldLight_Bank2C_Before = pc()
incsrc "Dungeons/mirror_shield_light.asm"
assert pc() == MirrorShieldLight_Bank2C_Before, "mirror_shield_light consumed bank $2C"

; Sky Quest NPC Progression, Ceremony, & OW $87 Tempest Harp Gate owns the Bank $78 tail ($78F060..$78FFFF); 0 B in $2C/$2B.
SkyD8Gate_Bank2C_Before = pc()
incsrc "Dungeons/sky_d8_gate.asm"
assert pc() == SkyD8Gate_Bank2C_Before, "sky_d8_gate consumed bank $2C"

assert pc() <= $2CF700 ; Somaria internal-landing helper owns the fixed tail
print "End of dungeons.asm               ", pc

; Bank $2C tail cursor. Sprites/Bosses/lanmola_expanded.asm orgs here after
; its vanilla hooks so this file does not leave a pushpc open.
DungeonBank2C_CodeResume = pc()

; Transfer Dungeon Map Graphics
; Module0E_03_01_00_PrepMapGraphics
org $0AE152 : JSL TransferDungeonMapGfx ; @hook module=Dungeons name=TransferDungeonMapGfx kind=jsl target=TransferDungeonMapGfx

; RoomTag_GetHeartForPrize
; Swap LW/DW check on spawn falling prize
org $01C71B : LDA.l $7EF37A ; Crystals in LW
org $01C727 : LDA.l $7EF374 ; Pendants in DW

RoomTag_OperateWaterFlooring = $01CC95

; Room $25 uses the lever to open its authored swim band, not a Swamp drain.
org $01CA94 ; @hook module=Dungeons name=WaterGate_Room25Tag_Hook kind=jml target=WaterGate_Room25Tag_Hook expected_m=8 expected_x=8 expected_exit_m=8 expected_exit_x=8
  JML WaterGate_Room25Tag_Hook
  NOP
assert pc() == $01CA99

org $01F195 ; Replace static LDA
LDA $0682

org $01F1C9 ; Replace static LDA
LDA $0682

; Water gate collision write + persistence
org $01F3D2 ; @hook module=Dungeons name=WaterGate_FillComplete_Hook kind=jml target=WaterGate_FillComplete_Hook expected_m=8 expected_x=8
  JML WaterGate_FillComplete_Hook
  NOP #4 ; Pad to 8 bytes (replaces STZ $1E + STZ $1F + JSL IrisSpotlight_ResetTable)

; Underworld_LoadRoom exit hook (torch loop end).
; IMPORTANT:
; We previously installed a JML hook here to run water-gate "room-entry restore"
; logic, but that global hook was implicated in deterministic dungeon transition
; corruption/blackouts.
;
; Persistence restore is now implemented via a safer room-load hook
; (see `Dungeons/Collision/custom_collision.asm`), so we keep this site vanilla.
org $0188DF ; @hook module=Dungeons name=Underworld_LoadRoom_ExitHook kind=patch expected_m=16 expected_x=16
  ; Keep vanilla branch opcode bytes at this site.
  ; Using an absolute literal with BNE here can mis-assemble the relative offset.
  db $D0, $E8
  SEP #$30


; RoomTag_WaterGate - redirect overlay data to custom water segments
org $01CBAC
  ; Use room-authored overlay tables generated from dungeon object data.
  JSL WaterGate_SelectOverlayPointer
  JSR RoomTag_OperateWaterFlooring
  NOP #4
