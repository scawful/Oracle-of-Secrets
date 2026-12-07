# Oracle of Secrets ROM bank map

Use this map to find the assembly or editor data behind banks `$20` through `$41`. Each row names known users of the bank. A LoROM bank such as `$3C` spans SNES addresses `$3C8000` through `$3CFFFF`, which correspond to headerless ROM file offsets `0x1E0000` through `0x1E7FFF`.

Before placing data, check the assembly origins, end assertions and active module flags for the intended build. The editor map records reservations in file offsets. The ownership manifest records bounded claims, including their conditions, and leaves unlisted space unclassified. [Editor reservations](../../Core/ZS%20ROM%20MAP.txt) · [Allocation ownership](../../Config/allocation_ownership.json)

| SNES bank | Contents and source |
| --- | --- |
| `$20` | Expanded music, including the underworld boss tracks at `$208000`. [Music assembly](../../Music/all_music.asm) |
| `$21`–`$22` | Editor title-screen and dungeon-map data in `$21:8000`–`$21:97F7`, World-2 OOST Tile16 LOW (`0x000`–`0x7FF`) in `$21:C000`–`$21:FFFF`, room headers in `$22`. The Deku Village foyer can add room data in `$22`. [Editor reservations](../../Core/ZS%20ROM%20MAP.txt) · [Tile16 bindings](../../Overworld/abyss_tile16_bank.asm) · [Foyer patches](../../Dungeons/deku_village_foyer.asm) |
| `$23` | Legacy dungeon-object reservation, including the retained D3 graphics window. Oracle graphics helpers and sheet-pointer tables occupy `$23FC00`–`$23FFFF`. [Editor reservations](../../Core/ZS%20ROM%20MAP.txt) · [Graphics sheet table](../../Core/gfx_sheet_table.asm) |
| `$24`–`$25` | Expanded overlays in `$24:8000`–`$24:BFFF`, World-2 OOST Tile16 HIGH (`0x800`–`0xFFF`) in `$24:C000`–`$24:FFFF`. Editor collision data and its pointer table share `$25` with the WaterFill reservation at file offsets `[0x12E000, 0x130000)`. [Editor reservations](../../Core/ZS%20ROM%20MAP.txt) · [Tile16 bindings](../../Overworld/abyss_tile16_bank.asm) · [WaterFill table](../../Dungeons/generated/water_fill_table.asm) |
| `$26`–`$27` | Editor overworld-map overflow in `$26` and expanded dungeon objects in `$27`. [Editor reservations](../../Core/ZS%20ROM%20MAP.txt) |
| `$28` | ZSCustomOverworld tables start at `$288000`. The native special-overworld directory starts at `$28F000` on supported ROMs. [Overworld tables](../../Overworld/ZSCustomOverworld.asm) · [Directory claim](../../Config/allocation_ownership.json) |
| `$29` | Editor dungeon objects, including the Yaze-owned D3 room streams and door suffixes at file offsets `[0x14841E, 0x1486B3)`. [Editor reservations](../../Core/ZS%20ROM%20MAP.txt) |
| `$2A` | Ganondorf starts at `$2A8000`. The Wisdom dream's Zelda graphics and palette start at `$2AF000`. [Ganondorf](../../Sprites/Bosses/ganondorf.asm) · [Dream graphics](../../Sprites/NPCs/dream_wisdom.asm) |
| `$2B` | Item code starts with the ocarina at `$2B8000`. The Giant Helmet ChuChu uses the tail from `$2BF600`. [Items](../../Items/all_items.asm) · [Ocarina](../../Items/ocarina.asm) · [Sprite placement](../../Sprites/all_sprites.asm) |
| `$2C` | Dungeon object handlers, room tags and dungeon-map graphics. [Dungeon assembly](../../Dungeons/dungeons.asm) · [Object handlers](../../Dungeons/Objects/object_handler.asm) |
| `$2D` | Inventory menu. [Menu assembly](../../Menu/menu.asm) |
| `$2E` | HUD code starts at `$2E8000`. The `$2EA800`–`$2EAFFF` region holds Manhandla helpers, Impa and Business Scrub code. [HUD](../../Menu/menu_hud.asm) · [Sprite placement](../../Sprites/all_sprites.asm) |
| `$2F` | Expanded messages start at `$2F8026`. Progression code starts at `$2FFE00`. [Messages](../../Core/message.asm) · [Progression](../../Core/progression.asm) |
| `$30`–`$32` | Sprite code and data. The sprite include file sets the origin for each bank and places individual sprites in other banks where needed. [Sprite assembly](../../Sprites/all_sprites.asm) |
| `$33` | Moosh graphics and form code, plus sky-room graphics and tables. [Forms](../../Masks/all_masks.asm) · [Sky rooms](../../Dungeons/sky_room_sky.asm) |
| `$34` | Overworld time system, overlays and custom graphics. [Overworld assembly](../../Overworld/overworld.asm) |
| `$35` | Deku Link graphics and form code. Booki and Pols Voice share the tail. [Forms](../../Masks/all_masks.asm) · [Sprite placement](../../Sprites/all_sprites.asm) |
| `$36` | Zora Link graphics and form code. The tail also holds dungeon webs and burnable-bush code. [Forms](../../Masks/all_masks.asm) · [Webs](../../Sprites/Objects/dungeon_web.asm) · [Burnable bushes](../../Items/fire_burn_bushes.asm) |
| `$37` | Bunny Link graphics and form code, with NPC code from `$37F200`. [Forms](../../Masks/all_masks.asm) · [NPC placement](../../Sprites/all_sprites.asm) |
| `$38` | Wolf Link graphics and form code. Deku flower wing graphics start at `$38F800`. [Forms](../../Masks/all_masks.asm) · [Wing graphics](../../Masks/deku_mask.asm) |
| `$39` | Minish Link graphics and form code, with Gust Jar code from `$39F000`. [Forms](../../Masks/all_masks.asm) · [Gust Jar](../../Items/gust_jar.asm) |
| `$3A` | Mask routines and the Deku bubble share this bank with opening and Part 00 cutscenes, boat code and other sprite routines. [Mask routines](../../Masks/mask_routines.asm) · [Opening](../../Core/Cutscene/opening.asm) · [Part 00](../../Core/part00.asm) · [Boat](../../Overworld/kalyxo_boat.asm) |
| `$3B` | Game Boy Color Link graphics and form code, with the Kydrog glade ambush at `$3BF400` when enabled. [Forms](../../Masks/all_masks.asm) · [Sprite placement](../../Sprites/all_sprites.asm) |
| `$3C` | Custom ASM and graphics. Debug tools use several origins when enabled. Manhandla patrol code starts at `$3CAC00`, attract graphics at `$3CC000`, and Manhandla runtime and sprite graphics occupy `$3CE000`–`$3CFFFF`. [Debug tools](../../Util/item_cheat.asm) · [Attract graphics](../../Dungeons/attract_royal_graphics.asm) · [Manhandla](../../Sprites/Bosses/manhandla_grotto.asm) |
| `$3D` | Editor expanded Tile16 definitions. Light World (`$00`–`$3F`) uses `$3D8000`; Worlds 1 (`$40`–`$7F`) and 2 (`$80`–`$BF`) use dedicated OOST split-16K banks (`$64C000/$67C000` and `$21C000/$24C000`) when active. [Tile16 bindings](../../Overworld/abyss_tile16_bank.asm) |
| `$3E`–`$3F` | Editor expanded Tile32 definitions, bottom-left and bottom-right quadrant tables respectively. [Editor reservations](../../Core/ZS%20ROM%20MAP.txt) · [Tile32 dictionary bindings](../../Scripts/Build/lyra_native_loaders.py) |
| `$40` | Light World map tiles and graphics at `$408000`, with source sprite sheets from `$40D000`. [World maps](../../Overworld/world_map.asm) · [Sheet placements](../../Core/Generated/source_sprite_sheets/sheet_overrides.asm) |
| `$41` | Dark World map tiles and graphics at `$418000`, with dungeon wall-kit streams from `$41D800`. [World maps](../../Overworld/world_map.asm) · [Wall kits](../../Dungeons/Data/kits/kits.asm) |

Outside this range, `$58` holds the title screen from `$588000` and attract actor choreography from `$58F000`. Other expansion banks have their own source and ownership entries. [Title screen](../../Core/title/title_screen.asm) · [Attract scenes](../../Dungeons/attract_royal_scenes.asm) · [Allocation ownership](../../Config/allocation_ownership.json)

Patches also target individual vanilla addresses. Follow each hook's `org` for the patched site and its jump or call for the implementation. [Core patches](../../Core/patches.asm) · [Debug hooks](../../Util/item_cheat.asm)
