; =============================================================================
; First-Class Expanded Dungeon Objects (OOSO v1, Type-1 Escape Opcode $F7)
;
; Wire format (5-byte in-stream record):
;   b0: [ x5..x0 | param[3:2] ]   x in 0..62
;   b1: [ y5..y0 | param[1:0] ]   y in 0..63
;   b2: $F7                       (Type-1 slot $01:83EE -> ExpandedObj_Bridge)
;   b3: expanded_id[7:0]          (0x001..0xFFF; 0x000 = invalid no-op)
;   b4: [ flags[3:0] | id[11:8] ] flags: 1=H_FLIP, 2=V_FLIP, 4=BOTH_BGS, 8=NO_COL
;   entry_flags bits: 0=allow_hv_flip, 1=both_bgs, 2=ora_0300, 3=ext8_param, 4=bg2_underlay ($10)
;
; Exclusive resources:
;   - Bank $01 ($0183EE 2B, $01B19E..$01B1A2 5B dead UNREACHABLE_01B19E)
;   - Bank $73 ($739000..$73CFFF, 16 KiB; zero bytes in Bank $2C / $2B)
; =============================================================================

pushpc

; 1) Type-1 routine pointer for opcode $F7 (vanilla $8AA3 = RoomDraw_Nothing_B)
assert read2($0183EE) == $8AA3, "Object 0xF7 pointer preimage changed"
org $0183EE ; @hook module=Dungeons name=ExpandedObj_TableEntry kind=data protected_size=2
  dw ExpandedObj_Bridge

; 2) 5-byte bridge inside dead vanilla code UNREACHABLE_01B19E ($01:B19E..$01:B1A3)
assert read4($01B19E) == $0007A9AA && read2($01B1A2) == $0480, "UNREACHABLE_01B19E preimage changed"
org $01B19E ; @hook module=Dungeons name=ExpandedObj_Bridge kind=jsl target=ExpandedObj_Dispatch expected_m=16 expected_x=16 expected_exit_m=16 expected_exit_x=16 protected_size=5
ExpandedObj_Bridge:
  JSL ExpandedObj_Dispatch
  RTS
assert pc() <= $01B1A4

org $739000 ; @manifest-org-bank=$73
assert read4($739000) == $00000000 || read4($739000) == $FFFFFFFF, "Bank $73 OOSO slot preimage is non-empty"

OOSO_EntryCount = $0029         ; 41 entries: $000..$028 ($004..$00F reserved null)

OOSO_Header:
  db "OOSO"                     ; +0x00: magic
  dw $0001                      ; +0x04: version = 1
  dw OOSO_EntryCount            ; +0x06: entry count (0..entry_count-1)
  dw $0010                      ; +0x08: entry stride = 16 bytes
  dw $0001                      ; +0x0A: flags (bit 0 = collision hook active)
  dl OOSO_Entries               ; +0x0C: 24-bit LoROM address of entry table
  db $00                        ; +0x0F: padding
assert pc() == $739010

OOSO_Entries:
  ; Entry $000: Null sentinel
  db $00, $00, $00, $00, $00, $00, $00, $00
  dl $000000 : dl $000000 : dw $FFFF

  ; Entry $001: minecart.cart_stop (CartStop)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $02, $02                   ; width_tiles = 2, height_tiles = 2
  db $03                        ; collision_kind = 3 (AutoCartStop)
  db $B7                        ; collision_arg = $B7 (N=$B7, S=$B8, W=$B9, E=$BA)
  db $06                        ; variant_count = 6 (params 0..5)
  db $00                        ; reserved
  dl CartStop_VariantTable      ; payload_ptr: 6 x [dl bytecode24, db flip_mask]
  dl $000000                    ; aux_ptr unused
  dw $FFFF                      ; legacy_alias = none

  ; Entry $002: kalyxo.paired_arch (12x8 N/S faces, OrientedVariants + BG2_UNDERLAY, no collision)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $11                        ; entry_flags = bit 0 (allow_hv_flip) | bit 4 (bg2_underlay)
  db $0C, $08                   ; width_tiles = 12, height_tiles = 8
  db $00                        ; collision_kind = 0 (custom collision / walls own collision)
  db $00                        ; collision_arg = 0
  db $02                        ; variant_count = 2 (0=upper_arch, 1=lower_arch)
  db $00                        ; reserved
  dl Kalyxo_PairedArch_VariantTable
  dl $000000
  dw $FFFF

  ; Entry $003: kalyxo.royal_crest (12x4 lowered winged crest, BytecodeTilemap + BG2_UNDERLAY)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $11                        ; entry_flags = bit 0 (allow_hv_flip) | bit 4 (bg2_underlay)
  db $0C, $04                   ; width_tiles = 12, height_tiles = 4
  db $00                        ; collision_kind = 0
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Kalyxo_RoyalCrest_Bin
  dl $000000
  dw $FFFF

  ; Entries $004..$00F: Reserved null slots (12 x 16B) ahead of Minish Slice 2 ($010..$017)
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $004
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $005
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $006
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $007
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $008
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $009
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $00A
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $00B
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $00C
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $00D
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $00E
  db $00, $00, $00, $00, $00, $00, $00, $00 : dl $000000 : dl $000000 : dw $FFFF ; $00F

  ; Entry $010: minish.pot_portal_overturned (4x4, PatternGrid $27 rim + $64 core)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $04                   ; width_tiles = 4, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_PotPortalOverturned_Bin
  dl Minish_Portal_PatternGrid_4x4
  dw $FFFF

  ; Entry $011: minish.pot_portal_upright (4x4, PatternGrid $27 rim + $64 core)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $04                   ; width_tiles = 4, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_PotPortalUpright_Bin
  dl Minish_Portal_PatternGrid_4x4
  dw $FFFF

  ; Entry $012: minish.rock_portal (4x4, PatternGrid $27 rim + $64 core)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $04                   ; width_tiles = 4, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_RockPortal_Bin
  dl Minish_Portal_PatternGrid_4x4
  dw $FFFF

  ; Entry $013: minish.wall_arch (4x3 N/S, OrientedVariants + PatternGrid $01/$65)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $03                   ; width_tiles = 4, height_tiles = 3
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $02                        ; variant_count = 2 (0=north_wall, 1=south_wall)
  db $00                        ; reserved
  dl Minish_WallArchNS_VariantTable
  dl Minish_WallArchNS_PatternGrid
  dw $FFFF

  ; Entry $014: minish.wall_arch_ew (3x4 E/W, OrientedVariants + PatternGrid $01/$65)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $03, $04                   ; width_tiles = 3, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $02                        ; variant_count = 2 (0=west_wall, 1=east_wall)
  db $00                        ; reserved
  dl Minish_WallArchEW_VariantTable
  dl Minish_WallArchEW_PatternGrid
  dw $FFFF

  ; Entry $015: minish.floor_grate (3x3, PatternGrid $65)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $03, $03                   ; width_tiles = 3, height_tiles = 3
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_FloorGrate_Bin
  dl Minish_FloorGrate_PatternGrid
  dw $FFFF

  ; Entry $016: minish.tiny_switch (2x2, OrientedVariants + PatternGrid $65)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $02, $02                   ; width_tiles = 2, height_tiles = 2
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $02                        ; variant_count = 2 (0=unpressed, 1=pressed)
  db $00                        ; reserved
  dl Minish_TinySwitch_VariantTable
  dl Minish_TinySwitch_PatternGrid
  dw $FFFF

  ; Entry $017: minish.root_crevice (4x3, PatternGrid $65)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $03                   ; width_tiles = 4, height_tiles = 3
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_RootCrevice_Bin
  dl Minish_RootCrevice_PatternGrid
  dw $FFFF

  ; Entry $018: minish.abyss_pot_portal (4x4 GBC, PatternGrid $27 rim + $64 core)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $04                   ; width_tiles = 4, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_AbyssPotPortal_Bin
  dl Minish_Portal_PatternGrid_4x4
  dw $FFFF

  ; Entry $019: minish.abyss_rock_portal (4x4 GBC, PatternGrid $27 rim + $64 core)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $04                   ; width_tiles = 4, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_AbyssRockPortal_Bin
  dl Minish_Portal_PatternGrid_4x4
  dw $FFFF

  ; Entry $01A: minish.abyss_root_arch (4x3 GBC N/S, OrientedVariants + PatternGrid $01/$65)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $03                   ; width_tiles = 4, height_tiles = 3
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $02                        ; variant_count = 2 (0=north_wall, 1=south_wall)
  db $00                        ; reserved
  dl Minish_AbyssRootArchNS_VariantTable
  dl Minish_WallArchNS_PatternGrid
  dw $FFFF

  ; Entry $01B: minish.abyss_stone_arch (4x3 GBC N/S, OrientedVariants + PatternGrid $01/$65)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $03                   ; width_tiles = 4, height_tiles = 3
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $02                        ; variant_count = 2 (0=north_wall, 1=south_wall)
  db $00                        ; reserved
  dl Minish_AbyssStoneArchNS_VariantTable
  dl Minish_WallArchNS_PatternGrid
  dw $FFFF

  ; Entry $01C: minish.abyss_gear_grate (3x3 GBC, PatternGrid $65)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $03, $03                   ; width_tiles = 3, height_tiles = 3
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_AbyssGearGrate_Bin
  dl Minish_FloorGrate_PatternGrid
  dw $FFFF

  ; Entry $01D: minish.abyss_tiny_switch (2x2 GBC, OrientedVariants + PatternGrid $65)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $02, $02                   ; width_tiles = 2, height_tiles = 2
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $02                        ; variant_count = 2 (0=unpressed, 1=pressed)
  db $00                        ; reserved
  dl Minish_AbyssTinySwitch_VariantTable
  dl Minish_TinySwitch_PatternGrid
  dw $FFFF

  ; Entry $01E: minish.abyss_crumble_root (4x3 GBC rails, PatternGrid $01 rows 0/2 + $FF row 1)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $03                   ; width_tiles = 4, height_tiles = 3
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl Minish_AbyssCrumbleRoot_Bin
  dl Minish_AbyssCrumbleRoot_PatternGrid
  dw $FFFF

  ; Entry $01F: d1.giant_acorn (6x5, D1 $5B arena giant props sheet slot 5, PatternGrid $01)
  ; Tiles + grid: Scripts/Generate/build_d1_giant_props.py (room $5B loads the sheet).
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $06, $05                   ; width_tiles = 6, height_tiles = 5
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl D1_GiantAcorn_Bin
  dl D1_GiantAcorn_PatternGrid
  dw $FFFF

  ; Entry $020: d1.giant_leaf (8x6, D1 $5B arena giant props sheet slot 5, PatternGrid $00 walkable)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $08, $06                   ; width_tiles = 8, height_tiles = 6
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00                        ; collision_arg = 0
  db $00                        ; variant_count = 0
  db $00                        ; reserved
  dl D1_GiantLeaf_Bin
  dl D1_GiantLeaf_PatternGrid
  dw $FFFF

  ; --- Minish Canopy House ($014D) Literal GBA Minish Cap Barrel House Kit ($021..$028) ---
  ; Entry $021: minish.giant_table (5x4, Slot 6, MC Barrel House giant leaf table + cup, solid)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $05, $04                   ; width_tiles = 5, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00, $00, $00
  dl Minish_GiantTable_Bin
  dl Minish_GiantTable_PatternGrid
  dw $FFFF

  ; Entry $022: minish.giant_book_stack (6x4, Slot 5, MC Barrel House wooden button shelf, OrientedVariants)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $06, $04                   ; width_tiles = 6, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00
  db $02                        ; variant_count = 2 (0=normal, 1=mirrored)
  db $00
  dl Minish_GiantBookStack_VariantTable
  dl Minish_GiantBookStack_PatternGrid
  dw $FFFF

  ; Entry $023: minish.giant_teacup (7x6, Slot 6, MC Barrel House giant teacup w/ melting candle, solid)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $07, $06                   ; width_tiles = 7, height_tiles = 6
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00, $00, $00
  dl Minish_GiantTeacup_Bin
  dl Minish_GiantTeacup_PatternGrid
  dw $FFFF

  ; Entry $024: minish.giant_spool_table (4x4, Slot 5, MC Barrel House golden nut/acorn bed, solid)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $04, $04                   ; width_tiles = 4, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00, $00, $00
  dl Minish_GiantSpoolTable_Bin
  dl Minish_GiantSpoolTable_PatternGrid
  dw $FFFF

  ; Entry $025: minish.giant_barrel_wall (6x6, Slot 5, MC Barrel House blue swirl carpet, walkable $00)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $06, $06                   ; width_tiles = 6, height_tiles = 6
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00, $00, $00
  dl Minish_GiantBarrelWall_Bin
  dl Minish_GiantBarrelWall_PatternGrid
  dw $FFFF

  ; Entry $026: minish.giant_thimble_pot (3x4, Slot 5, MC Barrel House blue button plates counter, solid)
  db $01                        ; draw_kind = 1 (BytecodeTilemap)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $03, $04                   ; width_tiles = 3, height_tiles = 4
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00, $00, $00
  dl Minish_GiantThimblePot_Bin
  dl Minish_GiantThimblePot_PatternGrid
  dw $FFFF

  ; Entry $027: minish.giant_floor_planks (OrientedVariants: 0=12x8 main floor, 1=10x2 N/S alcove, walkable $00)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $01                        ; entry_flags = bit 0 (allow_hv_flip)
  db $0C, $08                   ; width_tiles = 12, height_tiles = 8
  db $05                        ; collision_kind = 5 (PatternGrid)
  db $00
  db $02                        ; variant_count = 2 (0=main_12x8, 1=alcove_10x2)
  db $00
  dl Minish_GiantFloorPlanks_VariantTable
  dl Minish_GiantFloorPlanks_PatternGrid
  dw $FFFF

  ; Entry $028: minish.giant_rafter_beam (OrientedVariants: 0=MC curtained window 8x4, 1=MC south doorway 4x4, BG2_UNDERLAY)
  db $02                        ; draw_kind = 2 (OrientedVariants)
  db $11                        ; entry_flags = bit 0 (allow_hv_flip) | bit 4 (bg2_underlay)
  db $08, $04                   ; width_tiles = 8, height_tiles = 4
  db $00                        ; collision_kind = 0 (wall window / walkable doorway, no blocking collision)
  db $00
  db $02                        ; variant_count = 2 (0=north_window, 1=south_door)
  db $00
  dl Minish_GiantRafterBeam_VariantTable
  dl $000000
  dw $FFFF

assert pc() == $739010+(OOSO_EntryCount*16)

CartStop_VariantTable:
  dl CartStop_Bin : db $00      ; param 0: north ($B7)
  dl CartStop_Bin : db $02      ; param 1: south ($B8, V-flip)
  dl CartStop_Bin : db $00      ; param 2: west  ($B9)
  dl CartStop_Bin : db $01      ; param 3: east  ($BA, H-flip)
  dl CartStop_Bin : db $00      ; param 4: auto  (upright)
  dl CartStop_Bin : db $00      ; param 5: bumper_solid ($01)

CartStop_Bin:
  incbin Data/cart_stop.bin

Kalyxo_PairedArch_VariantTable:
  dl Kalyxo_UpperArch_Bin : db $00 ; param 0: upper_arch (south-facing)
  dl Kalyxo_LowerArch_Bin : db $00 ; param 1: lower_arch (north-facing)

Kalyxo_UpperArch_Bin:
  incbin Data/kalyxo/upper_arch.bin
Kalyxo_LowerArch_Bin:
  incbin Data/kalyxo/lower_arch.bin
Kalyxo_RoyalCrest_Bin:
  incbin Data/kalyxo/royal_crest.bin

Minish_WallArchNS_VariantTable:
  dl Minish_WallArchNS_Bin : db $00 ; param 0: north_wall
  dl Minish_WallArchNS_Bin : db $02 ; param 1: south_wall (V-flip)

Minish_WallArchEW_VariantTable:
  dl Minish_WallArchEW_Bin : db $00 ; param 0: west_wall
  dl Minish_WallArchEW_Bin : db $01 ; param 1: east_wall (H-flip)

Minish_TinySwitch_VariantTable:
  dl Minish_TinySwitchUp_Bin   : db $00 ; param 0: unpressed
  dl Minish_TinySwitchDown_Bin : db $00 ; param 1: pressed

Minish_AbyssRootArchNS_VariantTable:
  dl Minish_AbyssRootArchNS_Bin : db $00 ; param 0: north_wall
  dl Minish_AbyssRootArchNS_Bin : db $02 ; param 1: south_wall (V-flip)

Minish_AbyssStoneArchNS_VariantTable:
  dl Minish_AbyssStoneArchNS_Bin : db $00 ; param 0: north_wall
  dl Minish_AbyssStoneArchNS_Bin : db $02 ; param 1: south_wall (V-flip)

Minish_AbyssTinySwitch_VariantTable:
  dl Minish_AbyssTinySwitchUp_Bin   : db $00 ; param 0: unpressed
  dl Minish_AbyssTinySwitchDown_Bin : db $00 ; param 1: pressed

Minish_PotPortalOverturned_Bin:
  incbin Data/minish/pot_portal_overturned.bin
Minish_PotPortalUpright_Bin:
  incbin Data/minish/pot_portal_upright.bin
Minish_RockPortal_Bin:
  incbin Data/minish/rock_portal.bin
Minish_WallArchNS_Bin:
  incbin Data/minish/wall_arch_ns.bin
Minish_WallArchEW_Bin:
  incbin Data/minish/wall_arch_ew.bin
Minish_FloorGrate_Bin:
  incbin Data/minish/floor_grate.bin
Minish_TinySwitchUp_Bin:
  incbin Data/minish/tiny_switch_up.bin
Minish_TinySwitchDown_Bin:
  incbin Data/minish/tiny_switch_down.bin
Minish_RootCrevice_Bin:
  incbin Data/minish/root_crevice.bin

Minish_AbyssPotPortal_Bin:
  incbin Data/minish_abyss/abyss_pot_portal.bin
Minish_AbyssRockPortal_Bin:
  incbin Data/minish_abyss/abyss_rock_portal.bin
Minish_AbyssRootArchNS_Bin:
  incbin Data/minish_abyss/abyss_root_arch_ns.bin
Minish_AbyssStoneArchNS_Bin:
  incbin Data/minish_abyss/abyss_stone_arch_ns.bin
Minish_AbyssGearGrate_Bin:
  incbin Data/minish_abyss/abyss_gear_grate.bin
Minish_AbyssTinySwitchUp_Bin:
  incbin Data/minish_abyss/abyss_tiny_switch_up.bin
Minish_AbyssTinySwitchDown_Bin:
  incbin Data/minish_abyss/abyss_tiny_switch_down.bin
Minish_AbyssCrumbleRoot_Bin:
  incbin Data/minish_abyss/abyss_crumble_root.bin

D1_GiantAcorn_Bin:
  incbin Data/d1_giant_acorn.bin
D1_GiantLeaf_Bin:
  incbin Data/d1_giant_leaf.bin

; Host Minish Canopy House ($014D) OOSO $021..$028 payloads in Bank $68 free gap
; ($689A00..$689FFF, strictly after Slingshot_CodeEnd $68989B and before OOSX $68A000)
; so Bank $73 stays cleanly below CatsCuccos4Bpp_Bank73Start ($73A800).
pushpc
org $689A00 ; @manifest-org-bank=$68
MinishCanopyOOSO_Bank68Start:
Minish_GiantBookStack_VariantTable:
  dl Minish_GiantBookStack_Bin      : db $00 ; param 0: N-facing stack
  dl Minish_GiantBookStackFlip_Bin  : db $00 ; param 1: mirrored step-up stack

Minish_GiantTable_Bin:
  incbin Data/minish_giant_table.bin
Minish_GiantBookStack_Bin:
  incbin Data/minish_giant_book_stack.bin
Minish_GiantBookStackFlip_Bin:
  incbin Data/minish_giant_book_stack_flip.bin
Minish_GiantTeacup_Bin:
  incbin Data/minish_giant_teacup.bin
Minish_GiantSpoolTable_Bin:
  incbin Data/minish_giant_spool_table.bin
Minish_GiantBarrelWall_Bin:
  incbin Data/minish_giant_barrel_wall.bin
Minish_GiantThimblePot_Bin:
  incbin Data/minish_giant_thimble_pot.bin
Minish_GiantFloorPlanks_VariantTable:
  dl Minish_GiantFloorPlanks_Bin : db $00 ; param 0: 12x8 main floor
  dl Minish_GiantFloorAlcove_Bin : db $00 ; param 1: 10x2 N/S alcove strip
Minish_GiantFloorPlanks_Bin:
  incbin Data/minish_giant_floor_planks.bin
Minish_GiantFloorAlcove_Bin:
  incbin Data/minish_giant_floor_alcove.bin
Minish_GiantRafterBeam_VariantTable:
  dl Minish_GiantRafterBeam_Bin : db $00 ; param 0: north curtained window (8x4)
  dl Minish_GiantSouthDoor_Bin  : db $00 ; param 1: glowing south doorway (4x4)
Minish_GiantRafterBeam_Bin:
  incbin Data/minish_giant_rafter_beam.bin
Minish_GiantSouthDoor_Bin:
  incbin Data/minish_giant_south_door.bin

Minish_GiantTable_PatternGrid:
  incbin Data/minish_giant_table.grid.bin
Minish_GiantBookStack_PatternGrid:
  incbin Data/minish_giant_book_stack.grid.bin
Minish_GiantTeacup_PatternGrid:
  incbin Data/minish_giant_teacup.grid.bin
Minish_GiantSpoolTable_PatternGrid:
  incbin Data/minish_giant_spool_table.grid.bin
Minish_GiantBarrelWall_PatternGrid:
  incbin Data/minish_giant_barrel_wall.grid.bin
Minish_GiantThimblePot_PatternGrid:
  incbin Data/minish_giant_thimble_pot.grid.bin
Minish_GiantFloorPlanks_PatternGrid:
  incbin Data/minish_giant_floor_planks.grid.bin
MinishCanopyOOSO_Bank68End:
print "MinishCanopy OOSO Bank $68 end: ", pc, " (used ", dec(MinishCanopyOOSO_Bank68End-MinishCanopyOOSO_Bank68Start), " B, free ", dec($68A000-MinishCanopyOOSO_Bank68End), " B)"
assert pc() <= $68A000, "MinishCanopy OOSO Bank $68 payloads overlapped OOSX ($68A000)"
pullpc

Minish_Portal_PatternGrid_4x4:
  db 4, 4
  db $27, $27, $27, $27
  db $27, $64, $64, $27
  db $27, $64, $64, $27
  db $27, $27, $27, $27

Minish_WallArchNS_PatternGrid:
  db 4, 3
  db $01, $01, $01, $01
  db $01, $65, $65, $01
  db $01, $65, $65, $01

Minish_WallArchEW_PatternGrid:
  db 3, 4
  db $01, $01, $01
  db $01, $65, $65
  db $01, $65, $65
  db $01, $01, $01

Minish_FloorGrate_PatternGrid:
  db 3, 3
  db $65, $65, $65
  db $65, $65, $65
  db $65, $65, $65

Minish_TinySwitch_PatternGrid:
  db 2, 2
  db $65, $65
  db $65, $65

Minish_RootCrevice_PatternGrid:
  db 4, 3
  db $65, $65, $65, $65
  db $65, $65, $65, $65
  db $65, $65, $65, $65

Minish_AbyssCrumbleRoot_PatternGrid:
  db 4, 3
  db $01, $01, $01, $01
  db $FF, $FF, $FF, $FF
  db $01, $01, $01, $01

D1_GiantAcorn_PatternGrid:      ; $01 solid, $FF = keep (transparent corners)
  incbin Data/d1_giant_acorn.grid.bin
D1_GiantLeaf_PatternGrid:       ; $00 walkable (leaf lies flat), $FF = keep
  incbin Data/d1_giant_leaf.grid.bin

; =============================================================================
; ExpandedObj_Dispatch
; Entry: M=16, X=16, DBR=$00, DP=$0000
;   Y   = tilemap byte offset (y*64 + x)*2
;   $BF = 24-bit pointer to BG1 ($7E2000) or BG2 ($7E4000)
;   $B7 = 24-bit pointer to room object stream
;   $BA = byte offset of b3 in [$B7]
;   $B2 = param[3:2], $B4 = param[1:0]
; Exit:  M=16, X=16, DBR=$00, DP=$0000
;   $BA += 2 on ALL exit paths; preserves X, DBR, $00..$0E, and $BF/$C0/$C1.
; =============================================================================
ExpandedObj_Dispatch:
{
  PHB
  PHK : PLB                     ; DBR = $73
  PHX
  LDA.b $00 : PHA : LDA.b $02 : PHA
  LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA
  LDA.b $0C : PHA : LDA.b $0E : PHA
  LDA.b $BF : PHA               ; save original $BF/$C0 word

  ; Decode (orig_x, orig_y) from Y = ((orig_y * 64) + orig_x) * 2
  TYA : LSR : AND.w #$003F : STA.b $00
  TYA : ASL : XBA : AND.w #$003F : STA.b $02

  ; Read [b4|b3] = (flags << 12) | expanded_id and ALWAYS advance $BA += 2
  LDY.b $BA
  LDA.b [$B7],Y
  INY : INY
  STY.b $BA

  STA.b $06                     ; raw [b4|b3]
  AND.w #$0FFF
  BNE + : BRL .done_near : +
  CMP.w OOSO_Header+6
  BCC + : BRL .done_near : +
  ASL #4 : TAX                  ; X = expanded_id * 16

  ; Extract instance_flags (0..15) into $06
  LDA.b $06 : XBA : LSR #4 : AND.w #$000F : STA.b $06

  ; Arm Room-Load Collision pass if collision_kind != 0 && !(flags & $08)
  LDA.w OOSO_Entries+4,X
  AND.w #$00FF : BEQ .no_col_arm
  LDA.b $06 : BIT.w #$0008 : BNE .no_col_arm
  LDA.w #$5452 : STA.l MinecartTrack_Magic
  LDA.b $A0    : STA.l MinecartTrack_RoomTag
.no_col_arm

  ; Read draw_kind (low) & entry_flags (high)
  LDA.w OOSO_Entries+0,X
  STA.b $08
  AND.w #$00FF
  BEQ .done_near
  CMP.w #$0004 : BCS .done_near
  STA.b $04                     ; $04 = draw_kind (1..3)

  LDA.b $08 : XBA : AND.w #$00FF : STA.b $0A ; $0A = entry_flags

  ; Compute both_bgs = ((entry_flags & $02) != 0) || ((instance_flags & $04) != 0)
  STZ.b $08
  LDA.b $0A : BIT.w #$0002 : BNE .set_both_bgs
  LDA.b $06 : BIT.w #$0004 : BEQ +
.set_both_bgs
  LDA.w #$0001 : STA.b $08
+

  ; Decode param = (($B2 << 2) | $B4) & $000F
  LDA.b $B2 : ASL #2 : ORA.b $B4 : AND.w #$000F
  TAY                           ; Y = param (0..15)

  LDA.b $04
  CMP.w #$0003 : BEQ .do_parametric
  CMP.w #$0002 : BEQ .do_oriented

  ; draw_kind == 1 (BytecodeTilemap)
  LDA.w OOSO_Entries+8,X : STA.b $0C
  LDA.w OOSO_Entries+9,X : STA.b $0D
  LDA.b $0C : ORA.b $0D : BEQ .done_near
  LDA.b $06 : AND.w #$0003      ; flip_mask = instance_flags & 3
  BRL .draw_bytecode

.done_near
  BRL .done

.do_oriented
  LDA.w OOSO_Entries+6,X : AND.w #$00FF ; variant_count
  BEQ .done_near
  STA.b $04
  TYA : CMP.b $04 : BCC +
    LDA.w #$0000                ; clamp out-of-range param to 0
+
  ASL #2 : TAY                  ; Y = param * 4
  LDA.w OOSO_Entries+8,X : STA.b $0C
  LDA.w OOSO_Entries+9,X : STA.b $0D
  LDA.b $0C : ORA.b $0D : BEQ .done_near
  LDA.b [$0C],Y                 ; variant bytecode addr lo16
  PHA
  INY : INY
  LDA.b [$0C],Y                 ; lo8 = bank, hi8 = variant flip_mask
  STA.b $04
  AND.w #$00FF
  ORA $01,S
  BEQ .bad_variant_pop
  SEP #$20
  LDA.b $04 : STA.b $0E
  REP #$20
  PLA : STA.b $0C               ; [$0C] = 24-bit variant bytecode ptr
  LDA.b $04 : XBA : AND.w #$0003
  EOR.b $06 : AND.w #$0003      ; flip_mask = (variant_flip ^ instance_flip) & 3
  BRL .draw_bytecode

.bad_variant_pop
  PLA
  BRL .done

.do_parametric
  LDA.w OOSO_Entries+8,X : STA.b $0C
  LDA.w OOSO_Entries+9,X : STA.b $0D
  LDA.b $0C : ORA.b $0D : BEQ .done_near
  ; eff_param = ext8 ((flags<<4)|param) if entry_flags bit 3 set, else param
  TYA
  PHA                           ; $0B,S = eff_param
  LDA.b $0A : BIT.w #$0008 : BEQ +
    LDA.b $06 : ASL #4 : ORA $01,S : STA $01,S
+
  LDA.b $02 : XBA : LSR : PHA   ; orig_y << 7
  LDA.b $00 : ASL : ORA $01,S
  STA $01,S                     ; $09,S = orig_Y
  TXA : LSR #4 : PHA            ; $07,S = expanded_id
  LDA.b $08 : PHA               ; $05,S = both_bgs
  LDA.b $0C : PHA               ; $03,S = routine_lo16
  LDA.b $0E : AND.w #$00FF : PHA ; $01,S = routine_bank

.param_pass
  ; Stack: 1,S=bank, 3,S=lo16, 5,S=both_bgs, 7,S=expanded_id, 9,S=orig_Y, 11,S=eff_param
  LDA $07,S : STA.b $00         ; X = expanded_id
  LDA $09,S : STA.b $02         ; Y = orig_Y
  LDA $0B,S : STA.b $04         ; A = eff_param
  LDA $03,S : STA.b $0C
  LDA $01,S : STA.b $0E
  PHK : PER .after_param-1
  SEP #$20
  LDA.b $0E : PHA               ; target bank
  REP #$20
  LDA.b $0C : DEC A : PHA       ; target addr - 1
  PEA.w $0000 : PLB : PLB       ; DBR = $00 for parametric handler
  LDX.b $00
  LDY.b $02
  LDA.b $04
  RTL
.after_param
  REP #$30
  PHK : PLB                     ; restore DBR = $73
  LDA $05,S : BEQ .param_cleanup
  LDA.w #$0000 : STA $05,S
  LDA.b $BF : EOR.w #$6000 : STA.b $BF
  BRA .param_pass
.param_cleanup
  PLA : PLA : PLA : PLA : PLA : PLA
  BRL .done

; --- Common bytecode drawer (draw_kind 1 and 2) ---
; Entry: A = eff_flip (0..3), X = entry offset (id*16), [$0C] = bytecode_ptr,
;        $00 = orig_x, $02 = orig_y, $08 = both_bgs, $0A = entry_flags
.draw_bytecode
  ASL : TAY
  LDA.w .FlipEorLut,Y : STA.b $04 ; $04 = flip_eor ($0000/$4000/$8000/$C000)

  ; ora_mask = (entry_flags & $04) ? $0300 : $0000
  LDA.w #$0000
  PHA                           ; temporary ora_mask slot
  LDA.b $0A : BIT.w #$0004 : BEQ +
    LDA.w #$0300 : STA $01,S
+
  PLA : STA.b $06               ; $06 = ora_mask temporarily

  ; Push bg2_underlay, both_bgs, and ora_mask before width/height bounds scan
  LDA.b $0A : AND.w #$0010 : PHA ; stack +2 = bg2_underlay (entry_flags bit 4)
  LDA.b $08 : PHA               ; stack +2 = both_bgs
  LDA.b $06 : PHA               ; stack +2 = ora_mask

  ; width_tiles & height_tiles (compute from bytecode if either is 0)
  LDA.w OOSO_Entries+2,X : AND.w #$00FF : STA.b $0A
  LDA.w OOSO_Entries+3,X : AND.w #$00FF : TAX
  LDA.b $0A : BEQ .measure_dims
  CPX.w #$0000 : BNE .dims_ready
.measure_dims
  JSR ExpandedObj_MeasureBounds ; returns A=width, X=height (clamped >= 1)
  STA.b $0A
.dims_ready
  ; Stack frame for .draw_pass:
  ;   1,S = width_tiles
  ;   3,S = height_tiles
  ;   5,S = ora_mask
  ;   7,S = both_bgs
  ;   9,S = bg2_underlay
  PHX                           ; 3,S = height_tiles
  LDA.b $0A : PHA               ; 1,S = width_tiles

.draw_pass
  STZ.b $06                     ; cur_seg_off = 0
  LDY.w #$0000                  ; bytecode cursor

.seg_loop
  LDA.b [$0C],Y
  BNE +
  BRL .pass_done
+
  INY : INY
  STA.b $0A                     ; rem_hdr
  LDA.b $06 : STA.b $08         ; cur_tile_off = cur_seg_off

.tile_loop
  LDA.b [$0C],Y
  INY : INY
  TAX : BEQ .next_tile          ; skip zero words

  ORA $05,S                     ; apply ora_mask ($0000 or $0300)
  EOR.b $04                     ; apply flip_eor ($0000/$4000/$8000/$C000)
  PHA                           ; 1,S = final tile word (+2B shift)

  ; rel_x = ($08 >> 1) & $003F; mirror if H_FLIP (bit 14 -> V=1)
  LDA.b $08 : LSR : AND.w #$003F
  BIT.b $04 : BVC .no_h_mirror
    EOR.w #$FFFF : CLC : ADC $03,S ; width_tiles - 1 - rel_x
.no_h_mirror
  CLC : ADC.b $00               ; dest_x
  CMP.w #$0040 : BCS .skip_write_pop
  TAX                           ; X = dest_x (0..63)

  ; rel_y = ($08 >> 7) & $003F; mirror if V_FLIP (bit 15 -> N=1)
  LDA.b $08 : ASL : XBA : AND.w #$003F
  BIT.b $04 : BPL .no_v_mirror
    EOR.w #$FFFF : CLC : ADC $05,S ; height_tiles - 1 - rel_y
.no_v_mirror
  CLC : ADC.b $02               ; dest_y
  CMP.w #$0040 : BCS .skip_write_pop

  ; dest_offset = (dest_y << 7) | (dest_x << 1)
  XBA : LSR                     ; dest_y * 128 ($0000..$1F80)
  PHY                           ; preserve bytecode cursor (+2B)
  PHA                           ; row_off (+2B)
  TXA : ASL                     ; dest_x * 2
  ORA $01,S
  TAY                           ; Y = dest_offset
  LDA $0F,S : BEQ .write_fg     ; 15,S = bg2_underlay (5+4+2 = 11 -> +4 = 15)
  LDA.b $BF : CMP.w #$2000 : BNE .write_fg
    TYX
    LDA.b [$BF],Y               ; native BG1 tile word before overwrite
    AND.w #$DFFF                ; strip BG1 priority bit so BG2 sits behind Link
    STA.l $7E4000,X
.write_fg
  LDA $05,S                     ; final tile word (1+2+2 = 5,S)
  STA.b [$BF],Y
  PLA                           ; pop row_off
  PLY                           ; restore bytecode cursor
.skip_write_pop
  PLA                           ; pop final tile word

.next_tile
  INC.b $08 : INC.b $08
  LDA.b $0A : DEC A : STA.b $0A
  AND.w #$001F : BNE .tile_loop
  LDA.b $0A : XBA : AND.w #$00FF
  CLC : ADC.b $06 : STA.b $06   ; cur_seg_off += jump_bytes
  BRL .seg_loop

.pass_done
  LDA $07,S : BEQ .draw_cleanup ; check both_bgs
  LDA.w #$0000 : STA $07,S
  LDA.b $BF : EOR.w #$6000 : STA.b $BF
  BRL .draw_pass

.draw_cleanup
  PLA : PLA : PLA : PLA : PLA

.done
  PLA : STA.b $BF
  PLA : STA.b $0E : PLA : STA.b $0C
  PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04
  PLA : STA.b $02 : PLA : STA.b $00
  PLX
  PLB
  RTL

.FlipEorLut:
  dw $0000, $4000, $8000, $C000
}

; =============================================================================
; ExpandedObj_MeasureBounds
; Compute (width, height) from bytecode [$0C] when either declared dim is 0.
; Entry: M=16, X=16, $0A=declared_w, X=declared_h, [$0C]=bytecode_ptr
; Exit:  A=resolved_w (1..64), X=resolved_h (1..64); preserves $00..$04, $0C..$0E
; =============================================================================
ExpandedObj_MeasureBounds:
{
  LDA.b $0A : PHA               ; 7,S = declared_w
  PHX                           ; 5,S = declared_h
  LDA.w #$0000
  PHA                           ; 3,S = max_x
  PHA                           ; 1,S = max_y

  STZ.b $06                     ; cur_seg_off = 0
  LDY.w #$0000

.seg_loop
  LDA.b [$0C],Y
  BEQ .done
  INY : INY
  STA.b $0A                     ; rem_hdr
  LDA.b $06 : STA.b $08         ; cur_tile_off

.tile_loop
  LDA.b [$0C],Y
  INY : INY
  TAX : BEQ .next_tile
  LDA.b $08 : LSR : AND.w #$003F
  CMP $03,S : BCC +
    STA $03,S
+
  LDA.b $08 : ASL : XBA : AND.w #$003F
  CMP $01,S : BCC +
    STA $01,S
+

.next_tile
  INC.b $08 : INC.b $08
  LDA.b $0A : DEC A : STA.b $0A
  AND.w #$001F : BNE .tile_loop
  LDA.b $0A : XBA : AND.w #$00FF
  CLC : ADC.b $06 : STA.b $06
  BRA .seg_loop

.done
  LDA $01,S : INC A : TAX       ; computed_h = max_y + 1
  LDA $05,S : BEQ +
    TAX                         ; keep declared_h if non-zero
+
  LDA $03,S : INC A             ; computed_w = max_x + 1
  TAY
  LDA $07,S : BNE +
    TYA                         ; use computed_w if declared_w == 0
+
  STA $07,S                     ; save return width
  TXA : STA $05,S               ; save return height
  PLA : PLA                     ; pop max_y, max_x
  PLX                           ; X = resolved_h
  PLA                           ; A = resolved_w
  RTS
}

; =============================================================================
; ExpandedObj_StampCollisionEntry
; Entry: M=16, X=16, DBR=$7F, DP=$0000
;   A   = [b4|b3] = (flags<<12) | expanded_id
;   $08 = [b1|b0]
;   $06 = layer_base ($2000 or $3000)
;   $04 = low byte layer (0..2), bit 15 deferred auto-stop flag
; Exit:  M=16, X=16, DBR=$7F; preserves $00, $02, $06, $08, $0A, $0C, $0E, X, Y.
;   Sets bit 15 of $04 when collision_kind==3 && param==4 && !(flags&$08).
; =============================================================================
ExpandedObj_StampCollisionEntry:
{
  PHB
  PHX
  PHY
  TAX                           ; X = [b4|b3]
  LDA.b $00 : PHA : LDA.b $02 : PHA
  LDA.b $06 : PHA : LDA.b $08 : PHA
  LDA.b $0A : PHA : LDA.b $0C : PHA
  LDA.b $0E : PHA
  TXA

  STA.b $00                     ; raw [b4|b3]
  XBA : LSR #4 : AND.w #$000F
  BIT.w #$0008 : BNE .done_near ; instance NO_COLLISION
  STA.b $02                     ; $02 = instance_flags

  LDA.b $00 : AND.w #$0FFF
  BEQ .done_near
  CMP.l OOSO_Header+6
  BCS .done_near
  ASL #4 : TAX                  ; X = expanded_id * 16

  ; Check collision_kind != 0
  LDA.l OOSO_Entries+4,X        ; lo8=collision_kind, hi8=collision_arg
  STA.b $0A
  AND.w #$00FF
  BEQ .done_near
  STA.b $0C                     ; $0C = collision_kind

  ; Save instance_flags, compute both_bgs & param & (orig_x, orig_y)
  LDA.l OOSO_Entries+0,X        ; lo8=draw_kind, hi8=entry_flags
  STA.b $0E
  XBA : AND.w #$00FF
  BIT.w #$0002 : BNE .both_yes
  LDA.b $02 : BIT.w #$0004 : BNE .both_yes
  LDA.w #$0000
  BRA .both_set
.both_yes
  LDA.w #$0001
.both_set
  PHA                           ; 1,S = both_bgs
  LDA.b $02 : PHA               ; 1,S = instance_flags, 3,S = both_bgs

  ; param = ((b0 & 3) << 2) | (b1 & 3)
  LDA.b $08 : AND.w #$0003 : ASL #2 : STA.b $00
  LDA.b $08 : XBA : AND.w #$0003 : ORA.b $00
  TAY                           ; Y = param (0..15)

  ; orig_x, orig_y
  LDA.b $08 : LSR #2 : AND.w #$003F : STA.b $00
  LDA.b $08 : XBA : LSR #2 : AND.w #$003F : STA.b $02

  LDA.b $0C                     ; collision_kind
  CMP.w #$0001 : BEQ .col_uniform_rect
  CMP.w #$0003 : BEQ .col_auto_cart_stop
  CMP.w #$0005 : BEQ .col_pattern_grid_near
  PLA : PLA
.done_near
  BRL .done

.col_pattern_grid_near
  BRL .col_pattern_grid

.col_uniform_rect
  LDA.b $0A : XBA : AND.w #$00FF : STA.b $0A ; collision_arg
  LDA.l OOSO_Entries+2,X : AND.w #$00FF : STA.b $0C ; width_tiles
  LDA.l OOSO_Entries+3,X : AND.w #$00FF : STA.b $0E ; height_tiles
  PLA                           ; pop instance_flags
  PLA : STA.b $08               ; $08 = both_bgs
  JSR ExpandedObj_StampColRect
  BRL .done

.col_auto_cart_stop
  PLA                           ; pop instance_flags
  PLA : STA.b $08               ; $08 = both_bgs
  TYA                           ; param
  CMP.w #$0004 : BEQ .defer_auto_stop
  BCC .explicit_stop_dir
  CMP.w #$0005 : BEQ .bumper_solid
  BRL .done

.explicit_stop_dir
  ; tile = (collision_arg + param) & $00FF
  LDA.b $0A : XBA : AND.w #$00FF
  PHA
  TYA : CLC : ADC $01,S : AND.w #$00FF : STA.b $0A
  PLA
  BRA .stamp_2x2_col

.bumper_solid
  LDA.w #$0001 : STA.b $0A
.stamp_2x2_col
  LDA.w #$0002 : STA.b $0C : STA.b $0E
  JSR ExpandedObj_StampColRect
  BRL .done

.defer_auto_stop
  LDA.b $04 : ORA.w #$8000 : STA.b $04
  BRL .done

.col_pattern_grid
  ; Stack: 1,S = instance_flags, 3,S = both_bgs; Y = param; X = id*16; $0E = [entry_flags|draw_kind]
  ; Check draw_kind before writing aux_ptr into $0C..$0E!
  LDA $01,S : AND.w #$0003 : STA.b $0A
  LDA.b $0E : AND.w #$00FF
  CMP.w #$0002 : BNE .pg_flip_ready
  LDA.l OOSO_Entries+6,X : AND.w #$00FF ; variant_count
  BEQ .pg_flip_ready
  PHA
  TYA : CMP $01,S : BCC +
    LDA.w #$0000
+
  ASL #2 : TAY
  PLA                           ; pop variant_count
  LDA.l OOSO_Entries+8,X : STA.b $0C
  LDA.l OOSO_Entries+9,X : STA.b $0D
  LDA.b $0C : ORA.b $0D : BEQ .pg_flip_ready
    INY #2
    LDA.b [$0C],Y : XBA : AND.w #$0003
    EOR.b $0A : AND.w #$0003 : STA.b $0A

.pg_flip_ready
  LDA.l OOSO_Entries+11,X : STA.b $0C
  LDA.l OOSO_Entries+12,X : STA.b $0D
  LDA.b $0C : ORA.b $0D : BNE +
    PLA : PLA
    BRL .done
+
  PLA                           ; discard instance_flags
  PLA : STA.b $08               ; $08 = both_bgs
  LDA.b $0A : ASL : TAX
  LDA.l .ColFlipLut,X : STA.b $0A ; $0A: bit14=H_FLIP, bit15=V_FLIP

  LDY.w #$0000
  LDA.b [$0C],Y                 ; lo8 = gw, hi8 = gh
  TAY
  AND.w #$00FF
  BNE + : BRL .done : +
  CMP.w #$0041 : BCC + : BRL .done : +
  PHA                           ; 7,S = gw (temp)
  TYA : XBA : AND.w #$00FF
  BNE + : BRL .pg_bad_pop1 : +
  CMP.w #$0041 : BCC + : BRL .pg_bad_pop1 : +
  PHA                           ; 5,S = gh
  LDA.w #$0000
  PHA                           ; 3,S = row
  PHA                           ; 1,S = col
  ; Re-order stack so 1,S=col, 3,S=row, 5,S=gh, 7,S=gw: already in that order!
  LDY.w #$0002                  ; start of cells[]

.pg_cell_loop
  LDA.b [$0C],Y : INY
  AND.w #$00FF
  CMP.w #$00FF : BEQ .pg_next_cell
  PHA                           ; 1,S = cell byte (+2B shift)

  ; dest_col = H_FLIP ? (gw - 1 - col) : col
  LDA $03,S
  BIT.b $0A : BVC +
    EOR.w #$FFFF : CLC : ADC $09,S
+
  CLC : ADC.b $00               ; dest_x
  CMP.w #$0040 : BCS .pg_skip_pop
  TAX                           ; X = dest_x

  ; dest_row = V_FLIP ? (gh - 1 - row) : row
  LDA $05,S
  BIT.b $0A : BPL +
    EOR.w #$FFFF : CLC : ADC $07,S
+
  CLC : ADC.b $02               ; dest_y
  CMP.w #$0040 : BCS .pg_skip_pop

  ; colmap_off = (dest_y << 6) | dest_x
  ASL #6
  PHA : TXA : ORA $01,S : TAX : PLA
  LDA.b $08 : BEQ .pg_single_layer
  PLA                           ; A = cell byte
  SEP #$20
  STA.w $2000,X
  STA.w $3000,X
  REP #$20
  BRA .pg_next_cell

.pg_single_layer
  TXA : CLC : ADC.b $06 : TAX
  PLA                           ; A = cell byte
  SEP #$20
  STA.w $0000,X
  REP #$20
  BRA .pg_next_cell

.pg_skip_pop
  PLA

.pg_next_cell
  LDA $01,S : INC A : STA $01,S
  CMP $07,S : BCC .pg_cell_loop
  LDA.w #$0000 : STA $01,S
  LDA $03,S : INC A : STA $03,S
  CMP $05,S : BCC .pg_cell_loop
  PLA : PLA : PLA : PLA
  BRA .done

.pg_bad_pop1
  PLA

.done
  PLA : STA.b $0E : PLA : STA.b $0C
  PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $02
  PLA : STA.b $00
  PLY
  PLX
  PLB
  RTL

.ColFlipLut:
  dw $0000, $4000, $8000, $C000
}

; =============================================================================
; ExpandedObj_StampColRect (Local Bank $73 helper)
; Entry: M=16, X=16, DBR=$7F
;   $00 = orig_x (0..63), $02 = orig_y (0..63), $06 = layer_base ($2000/$3000)
;   $08 = both_bgs (0/1), $0A = tile (0..$FF), $0C = width, $0E = height
; Preserves $06, $08; clobbers $00, $0C, $0E, A, X, Y.
; =============================================================================
ExpandedObj_StampColRect:
{
  LDA.b $00 : CMP.w #$0040 : BCS .rts
  LDA.b $02 : CMP.w #$0040 : BCS .rts
  LDA.b $0C : BEQ .rts
  LDA.b $0E : BEQ .rts

  ; Clamp width to 64 - orig_x
  LDA.w #$0040 : SEC : SBC.b $00
  CMP.b $0C : BCS +
    STA.b $0C
+
  ; Clamp height to 64 - orig_y
  LDA.w #$0040 : SEC : SBC.b $02
  CMP.b $0E : BCS +
    STA.b $0E
+
  ; row_off = (orig_y << 6) | orig_x -> $00
  LDA.b $02 : ASL #6 : ORA.b $00 : STA.b $00

.row_loop
  LDA.b $08 : BNE .row_both
  LDA.b $00 : CLC : ADC.b $06 : TAX
  LDY.b $0C
  SEP #$20
  LDA.b $0A
.col_one
  STA.w $0000,X
  INX : DEY : BNE .col_one
  REP #$20
  BRA .row_next

.row_both
  LDX.b $00
  LDY.b $0C
  SEP #$20
  LDA.b $0A
.col_both
  STA.w $2000,X
  STA.w $3000,X
  INX : DEY : BNE .col_both
  REP #$20

.row_next
  LDA.b $00 : CLC : ADC.w #$0040 : STA.b $00
  DEC.b $0E : BNE .row_loop

.rts
  RTS
}

; =============================================================================
; ExpandedObj_ResolveAutoStop
; Pass 2: re-scan layers 0..2 from [$00], resolving every $F7 record with
;   collision_kind == 3 && param == 4 && !(flags & $08)
; by probing 2-tile cardinal neighbors in COLMAP ($7F2000/$7F3000):
;   (x,y+2)->$B7, (x,y-2)->$B8, (x+2,y)->$B9, (x-2,y)->$BA, isolated->$B7
; Entry: M=16, X=16, DBR=$7F, DP=$0000, [$00]=24-bit room object stream ptr
; Exit:  M=16, X=16, DBR=$7F; preserves $00..$0E, X, Y.
; =============================================================================
ExpandedObj_ResolveAutoStop:
{
  PHB
  PHX
  PHY
  LDA.b $00 : PHA : LDA.b $02 : PHA
  LDA.b $04 : PHA : LDA.b $06 : PHA
  LDA.b $08 : PHA : LDA.b $0A : PHA
  LDA.b $0C : PHA : LDA.b $0E : PHA

  STZ.b $04                     ; layer = 0
  LDA.w #$2000 : STA.b $06      ; layer 0 COLMAPA
  LDY.w #$0002                  ; skip floor + layout bytes

.scan_next
  LDA.b [$00],Y
  CMP.w #$FFFF : BEQ .end_layer
  CMP.w #$FFF0 : BEQ .skip_doors
  STA.b $08
  AND.w #$00FC : CMP.w #$00FC : BEQ .adv3 ; Type 2 (b0 >= $FC)
  INY #2
  LDA.b [$00],Y : AND.w #$00FF
  INY
  CMP.w #$00F7 : BNE .scan_next ; Type 1/3 already consumed 3B
  LDA.b [$00],Y                 ; [b4|b3]
  INY #2                        ; consume 2 extension bytes (5B total)

  ; Filter: !(flags & $08), param == 4, valid entry, collision_kind == 3
  STA.b $0A
  XBA : LSR #4 : AND.w #$000F
  BIT.w #$0008 : BNE .scan_next
  STA.b $0E                     ; instance_flags

  ; param = ((b0 & 3) << 2) | (b1 & 3)
  LDA.b $08 : AND.w #$0003 : ASL #2 : STA.b $0C
  LDA.b $08 : XBA : AND.w #$0003 : ORA.b $0C
  CMP.w #$0004 : BNE .scan_next

  LDA.b $0A : AND.w #$0FFF
  BEQ .scan_next
  CMP.l OOSO_Header+6 : BCS .scan_next
  ASL #4 : TAX
  LDA.l OOSO_Entries+4,X        ; lo8=collision_kind, hi8=collision_arg
  AND.w #$00FF
  CMP.w #$0003 : BNE .scan_next

  PHY
  JSR ExpandedObj_ResolveOneAutoStop
  PLY
  BRA .scan_next

.adv3
  INY #3
  BRA .scan_next

.skip_doors
  INY #2
.door_loop
  LDA.b [$00],Y
  INY #2
  CMP.w #$FFFF : BNE .door_loop
  BRA .next_layer

.end_layer
  INY #2
.next_layer
  INC.b $04
  LDA.b $04 : AND.w #$00FF
  CMP.w #$0003 : BCS .done
  CMP.w #$0001 : BNE .layer2_base
  LDA.w #$3000 : STA.b $06
  BRL .scan_next
.layer2_base
  LDA.w #$2000 : STA.b $06
  BRL .scan_next

.done
  PLA : STA.b $0E : PLA : STA.b $0C
  PLA : STA.b $0A : PLA : STA.b $08
  PLA : STA.b $06 : PLA : STA.b $04
  PLA : STA.b $02 : PLA : STA.b $00
  PLY
  PLX
  PLB
  RTL
}

; =============================================================================
; ExpandedObj_ResolveOneAutoStop (Local Bank $73 helper)
; Entry: M=16, X=16, DBR=$7F
;   X = entry offset (id*16), $06 = layer_base, $08 = [b1|b0], $0E = instance_flags
; Preserves $00, $02, $04, $06, $08.
; =============================================================================
ExpandedObj_ResolveOneAutoStop:
{
  LDA.b $00 : PHA : LDA.b $02 : PHA ; preserve caller stream ptr ($00..$02)

  ; orig_x -> $00, orig_y -> $02
  LDA.b $08 : LSR #2 : AND.w #$003F : STA.b $00
  LDA.b $08 : XBA : LSR #2 : AND.w #$003F : STA.b $02

  ; both_bgs = ((entry_flags & $02) != 0) || ((instance_flags & $04) != 0)
  LDA.l OOSO_Entries+0,X : XBA : AND.w #$00FF
  BIT.w #$0002 : BNE .both_yes
  LDA.b $0E : BIT.w #$0004 : BNE .both_yes
  LDA.w #$0000
  BRA .both_done
.both_yes
  LDA.w #$0001
.both_done
  PHA                           ; 3,S = both_bgs
  LDA.l OOSO_Entries+4,X : XBA : AND.w #$00FF
  PHA                           ; 1,S = base_tile ($B7)

  ; 1) Probe South (x, y+2) -> base+0 ($B7)
  LDA.b $02 : CMP.w #$003E : BCS .probe_north
  CLC : ADC.w #$0002 : ASL #6 : ORA.b $00 : CLC : ADC.b $06 : TAX
  LDA.w $0000,X : AND.w #$00FF
  JSR ExpandedObj_IsRailTile : BCC .probe_north
    LDA $01,S
    BRL .resolved

.probe_north
  ; 2) Probe North (x, y-2) -> base+1 ($B8)
  LDA.b $02 : CMP.w #$0002 : BCC .probe_east
  SEC : SBC.w #$0002 : ASL #6 : ORA.b $00 : CLC : ADC.b $06 : TAX
  LDA.w $0000,X : AND.w #$00FF
  JSR ExpandedObj_IsRailTile : BCC .probe_east
    LDA $01,S : INC A
    BRA .resolved

.probe_east
  ; 3) Probe East (x+2, y) -> base+2 ($B9)
  LDA.b $00 : CMP.w #$003E : BCS .probe_west
  LDA.b $02 : ASL #6 : ORA.b $00 : CLC : ADC.w #$0002 : CLC : ADC.b $06 : TAX
  LDA.w $0000,X : AND.w #$00FF
  JSR ExpandedObj_IsRailTile : BCC .probe_west
    LDA $01,S : CLC : ADC.w #$0002
    BRA .resolved

.probe_west
  ; 4) Probe West (x-2, y) -> base+3 ($BA)
  LDA.b $00 : CMP.w #$0002 : BCC .isolated
  LDA.b $02 : ASL #6 : ORA.b $00 : SEC : SBC.w #$0002 : CLC : ADC.b $06 : TAX
  LDA.w $0000,X : AND.w #$00FF
  JSR ExpandedObj_IsRailTile : BCC .isolated
    LDA $01,S : CLC : ADC.w #$0003
    BRA .resolved

.isolated
  LDA $01,S

.resolved
  AND.w #$00FF : STA.b $0A      ; tile
  PLA                           ; discard base_tile
  LDA.b $08 : PHA               ; preserve $08 ([b1|b0]) across .StampColRect
  LDA $03,S : STA.b $08         ; $08 = both_bgs
  LDA.w #$0002 : STA.b $0C : STA.b $0E
  JSR ExpandedObj_StampColRect
  PLA : STA.b $08               ; restore $08 ([b1|b0])
  PLA                           ; discard both_bgs

  PLA : STA.b $02 : PLA : STA.b $00
  RTS
}

; Returns Carry set iff A (0..$FF) is a minecart rail tile ($B0..$BE or $D0..$D3).
ExpandedObj_IsRailTile:
{
  CMP.w #$00B0 : BCC .no
  CMP.w #$00BF : BCC .yes
  CMP.w #$00D0 : BCC .no
  CMP.w #$00D4 : BCC .yes
.no
  CLC
  RTS
.yes
  SEC
  RTS
}

incsrc "Dungeons/Objects/expanded_object_placements.asm"
incsrc "Dungeons/estate_sealed_decor.asm"

ExpandedObj_Bank73_End:
print "ExpandedObjects Bank73 Free Space ($73D000): ", dec($73D000-ExpandedObj_Bank73_End), " bytes"
incsrc "Dungeons/d3_prison_objects.asm"
incsrc "Dungeons/Objects/loose_rubble.asm"

assert pc() <= $73D000, "ExpandedObjects exceeded Bank $73 OOSO slice ($739000-$73CFFF)"
if defined("CatsCuccos4Bpp_Bank73Start")
  assert pc() <= CatsCuccos4Bpp_Bank73Start, "ExpandedObjects overlapped CatsCuccos4Bpp Bank $73 slice"
endif

pullpc
