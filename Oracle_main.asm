; The Legend of Zelda: Oracle of Secrets
; Composed by Scawful
;
; This entry point assembles the core and enabled modules in dependency order.
; Graphics overrides follow the relocated sheet table.
; See Docs/Technical/ROM_Bank_Map.md for bank contents and editor reservations.

incsrc "Util/macros.asm"
incsrc "Config/module_flags.asm"
incsrc "Config/feature_flags.asm"
; Resource bodies remain opt-in until the saved-ROM compiler binds them.
if not(defined("SPECIAL_OVERWORLD_RESOURCES_ENABLED"))
  !SPECIAL_OVERWORLD_RESOURCES_ENABLED = 0
endif
; Palette lifecycle remains opt-in until the resident palette compiler binds it.
if not(defined("SPECIAL_OVERWORLD_PALETTE_ENABLED"))
  !SPECIAL_OVERWORLD_PALETTE_ENABLED = 0
endif
assert !SPECIAL_OVERWORLD_PALETTE_ENABLED == 0 || !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
; The input descriptor selects native readers; stale cache files cannot
; activate them for a direct legacy assembly. Build regenerates this include.
if read4($28F000) == $4F534F4F && read4($28F004) == $32393157
  if read2($28F008) == $0003 || read2($28F008) == $0004 || read2($28F008) == $0005
    assert canreadfile1(".cache/special_overworld_reader_constants.asm", 0), "Run build_rom.sh to generate native reader constants"
    incsrc ".cache/special_overworld_reader_constants.asm"
    assert !SPECIAL_OVERWORLD_NATIVE == 1, "Native reader constants do not match the selected ROM"
    assert read4($28F01C) == !SPECIAL_OVERWORLD_DIRECTORY_CRC, "Native reader constants are stale; run build_rom.sh"
    if read2($28F008) == $0005
      assert !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1, "Revision5 requires explicit semantic Build admission"
      assert defined("SPECIAL_OVERWORLD_SEMANTIC_REVISION"), "Revision5 semantic bindings are missing"
      assert !SPECIAL_OVERWORLD_SEMANTIC_REVISION == 5, "Revision5 semantic bindings have the wrong format"
    endif
  endif
endif
if !SPECIAL_OVERWORLD_PALETTE_ENABLED == 1
  assert !SPECIAL_OVERWORLD_NATIVE == 1, "Native palette lifecycle requires native readers"
  assert !DISABLE_OVERWORLD == 0, "Native palette lifecycle requires the overworld module"
endif
incsrc "Core/structs.asm"

; Vanilla WRAM and SRAM
incsrc "Core/ram.asm"

namespace Oracle
{
  ; Core always included — symbols, RAM, SRAM, message system
  incsrc "Core/link.asm"
  incsrc "Core/sram.asm"
  incsrc "Core/symbols.asm"
  assert !DISABLE_OVERWORLD == 0, "Kalyxo ferry requires the overworld module"
  incsrc "Core/message.asm"
  incsrc "Core/progression.asm"
  incsrc "Core/Cutscene/director.asm"
  !OCARINA_SONGS_ENGINE_INCLUDED = 1
  incsrc "Items/ocarina_songs_engine.asm"
  !NMI_ARBITER_DEFINED = 1
  if !DISABLE_ITEMS == 0
    !LENS_TRUESIGHT_API = 1
  endif

  if !DISABLE_SPRITES == 0 && !DISABLE_MASKS == 0 && !DISABLE_ITEMS == 0 && !DISABLE_MENU == 0
    !TAIL_POND_SCENE_ENABLED = 1
  endif
  if !DISABLE_MENU == 0
    !WARDROBE_DEFINED = 1
  endif
  if !DISABLE_MENU == 0 && !DISABLE_ITEMS == 0
    !FORM_HUD_ICONS_DEFINED = 1
  endif
  !PART00_POLISH_DEFINED = 1
  if !DISABLE_OVERWORLD == 0 && !DISABLE_SPRITES == 0 && !DISABLE_MASKS == 0 && !DISABLE_ITEMS == 0
    !LYRA_SEA_QUESTS_DEFINED = 1
  endif
  if !DISABLE_ITEMS == 0
    !COL21_ITEMS_DEFINED = 1
    !OOSI_EXTENDED_RECEIPTS = 1
  endif

  ; Module switches are defined in Config/module_flags.asm.
  if !DISABLE_MUSIC == 0
    %log_section("Music", !LOG_MUSIC)
    incsrc "Music/all_music.asm"
  else
    print "*** MUSIC DISABLED ***"
  endif

  if !DISABLE_OVERWORLD == 0
    !ABYSS_TILE16_BANK_ACTIVE = 1
    %log_section("Overworld", !LOG_OVERWORLD)
    incsrc "Overworld/colorsub_lut.asm"
    incsrc "Overworld/overworld.asm"
    incsrc "Core/credits_text.asm" ; staff-roll names (generate_credits_text.py)
  else
    print "*** OVERWORLD DISABLED ***"
  endif

  if !DISABLE_DUNGEON == 0
    %log_section("Dungeon", !LOG_DUNGEON)
    incsrc "Dungeons/dungeons.asm"
  else
    print "*** DUNGEON DISABLED ***"
  endif

  if !DISABLE_SPRITES == 0
    %log_section("Sprites", !LOG_SPRITES)
    incsrc "Sprites/all_sprites.asm"
    incsrc "Sprites/Bosses/tail_gallery.asm"
    incsrc "Sprites/NPCs/abyss_gbc_npcs.asm"
  else
    print "*** SPRITES DISABLED ***"
  endif

  if !DISABLE_MASKS == 0
    %log_section("Masks", !LOG_MASKS)
    incsrc "Masks/all_masks.asm"
  else
    print "*** MASKS DISABLED ***"
  endif

  if !DISABLE_ITEMS == 0
    %log_section("Items", !LOG_ITEMS)
    !TAP_ROLL_DEFINED = 1
    incsrc "Items/rocs_cape.asm"
    incsrc "Items/all_items.asm"
    if !DISABLE_DUNGEON == 0
      incsrc "Dungeons/sky_elevation.asm"
    endif
    incsrc "Items/col21_items.asm"
    incsrc "Core/Generated/extended_receipts.asm"
    if defined("LYRA_SEA_QUESTS_DEFINED")
      incsrc "Overworld/lyra_sea_quests.asm"
    endif
    if defined("SpecialSoaring_Count") && defined("FEATHER_FLIP_DEFINED")
      assert SpecialSoaring_CodeEnd <= FeatherFlip_Bank5FStart, "SpecialSoaring_CodeEnd overruns FeatherFlip_Bank5FStart ($5FE800)"
    endif
  else
    print "*** ITEMS DISABLED ***"
  endif

  if !DISABLE_MENU == 0
    %log_section("Menu", !LOG_MENU)
    incsrc "Menu/menu.asm"
    incsrc "Menu/menu_debug.asm"
    incsrc "Core/Generated/wardrobe_sheets.asm"
    incsrc "Menu/menu_wardrobe.asm"
  else
    print "*** MENU DISABLED ***"
  endif

  if !DISABLE_SPRITES == 0 && !DISABLE_ITEMS == 0
    incsrc "Core/finale_cutscenes.asm"
  endif

  incsrc "Core/Cutscene/opening.asm"
  incsrc "Core/Cutscene/attract_storybook.asm"
  incsrc "Core/title/title_screen.asm"
  incsrc "Core/title/file_select.asm"
  incsrc "Sprites/Players/player2.asm"

  ; Part00 and the Wisdom dream share the room-sprites hook at $09C2C3.
  incsrc "Core/part00.asm"

  ; Dream entry effect in Maple's hut (default on; see Util/macros.asm).
  ; Own region $2BF000; Part00_RoomSprites restores its colour math.
  if !DISABLE_SPRITES == 0
    incsrc "Sprites/NPCs/dream_entry_fx.asm"
  endif

  if !ENABLE_DEBUG_TOOLS == 1
    incsrc "Util/item_cheat.asm"
  endif

  if !DISABLE_PATCHES == 0
    incsrc "Core/patches.asm"
    incsrc "Core/quest_bank6b.asm"
    if !DISABLE_SPRITES == 0
      incsrc "Sprites/Bosses/boss_bank_tails.asm"
    endif
  else
    print "*** PATCHES DISABLED ***"
  endif

  incsrc "Core/nmi_arbiter.asm"

  incsrc "Core/fastrom_boot.asm"

  ; Native BRK/COP -> SRAM crash record + crash screen (!ENABLE_CRASH_HANDLER).
  incsrc "Core/crash_handler.asm"

  ; Test-only: pin GetRandomInt's H-counter term (!ENABLE_RNG_PIN, default 0).
  incsrc "Core/rng_pin.asm"

  if !DISABLE_ITEMS == 0
    !ABYSS_GBC_ITEMS_FX_NMI_UPLOAD = 1
  endif
  !ABYSS_MINIBOSS_NMI_UPLOAD = 1
  incsrc "Core/nmi_uploads.asm"

  print ""
  print "Finished applying patches"
}
namespace off

; ZSCustomOverworld operates outside Oracle namespace (global scope)
if !DISABLE_OVERWORLD == 0
  incsrc "Overworld/ZSCustomOverworld.asm"
  %log_end("ZSCustomOverworld.asm", !LOG_OVERWORLD)
  ; QUEUE152: Ranch exit $2E landing beside DefaultNpc (vG XY).
  incsrc "Overworld/ranch_exit_2e_landing.asm"
else
  print "*** ZSCustomOverworld DISABLED ***"
endif

; OOSX v1 Stage A data tables & runtime hooks ($6D:8000..$6D:9FFF, 0 B Bank $2B delta).
namespace Oracle
  incsrc "Core/oosx_expansion.asm"
namespace off

; Relocated graphics sheet pointer table (copies the base ROM rows).
incsrc "Core/gfx_sheet_table.asm"
incsrc "Core/link_sheet_patch.asm"

; OOST v1 dedicated World-1 (Eon Abyss) Tile16 bank header & hooks ($0F:FF10, Banks $64/$67, code $6A:F000).
if !DISABLE_OVERWORLD == 0
  incsrc "Overworld/abyss_tile16_bank.asm"
endif

; Source-owned compressed sheets patch their streams and rows of the table above.
incsrc "Core/Generated/source_sprite_sheets/sheet_overrides.asm"
if !DISABLE_MENU == 0
  incsrc "Core/Generated/menu_icons/menu_icon_overrides.asm"
endif
if !DISABLE_DUNGEON == 0
  incsrc "Core/Generated/dungeon_bg_sheets/bg_sheet_overrides.asm"
endif
if !WALLSEL_GFX == 1
  incsrc "Dungeons/wall_profile_gfx.asm"
endif
if !DISABLE_ITEMS == 0
  namespace Oracle
    incsrc "Items/abyss_gbc_items_fx.asm"
  namespace off
endif

; Readers are emitted after the current source callers and graphics overrides.
if !SPECIAL_OVERWORLD_NATIVE == 1
  assert !DISABLE_OVERWORLD == 0, "Native special overworld requires the overworld module"
  incsrc "Overworld/lyra_native_loaders.asm"
  !LYRA_TERRAIN_MEMO = 1                ; entrance reads go through Lyra_TerrainWordMemo (tile_type_fast.asm)
  incsrc "Overworld/special_overworld_resident.asm"
  incsrc "Overworld/special_overworld_graphics.asm"
  incsrc "Overworld/special_overworld_palette.asm"
  if read2($28F008) == $0004 || read2($28F008) == $0005
    assert defined("SPECIAL_OVERWORLD_NATIVE_COMPILED"), "Run build_rom.sh to compile saved native resources"
    assert !SPECIAL_OVERWORLD_NATIVE_COMPILED == 1
  endif
  if !SPECIAL_OVERWORLD_NATIVE_COMPILED == 1
    incsrc ".cache/special_overworld_native_data.asm"
  endif
endif

if !DISABLE_OVERWORLD == 0
  incsrc "Overworld/tile_type_fast.asm"
  incsrc "Overworld/sprite_proximity_fast.asm"
endif
