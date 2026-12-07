# Choosing a Tile16 ID for overworld art

A Tile16 definition describes a 16 × 16 pixel square using four existing 8 × 8 characters. Each quadrant selects a character, palette, flips and priority. Painting a square on the map places a reference to that definition. Every placement that resolves to the same definition sees an edit to it.

## Choose the scope first

| Where the art belongs | Which definition to edit |
| --- | --- |
| Light World, physical pages `$00–$3F` | With OOST World-1 and World-2 splits active, Light World owns `$3D:8000` exclusively. On a W1-only split, Light and Special share `$3D:8000`. |
| Eon Abyss, `$40–$7F` | With the OOST World-1 split active (`$64:C000/$67:C000`), select the Abyss map and edit its own bank in the Tile16 Editor. On an unsplit project all three worlds share the original bank. |
| Special Overworld, `$80–$BF` | With the OOST World-2 split active (`$21:C000/$24:C000`), select the Special map and edit its own bank in the Tile16 Editor. For a meaning confined to one physical page, use that page's Record 413 override in a revision-5 project with page Tile16 support. |
| Dungeon interior | Use the Dungeon Editor. Room objects and their draw patterns select dungeon BG characters from the room's loaded blockset and sheets. Check the room's palette, layers and collision separately. The two overworld banks and Record 413 supply no extra dungeon object IDs, characters or collision slots. |

A physical page holds 32 × 32 placements. A large area joins four pages, a wide or tall area joins two. Every physical page can address `$000–$FFF`. In Wayward, parent `$23` joins `$23/$24/$2B/$2C`. An ID used once across those four pages still consumes just one bank definition.

## Find a free definition

Run the census on the **saved editable ROM**, with its project and a complete Oracle source checkout. Select `lw` for Light World, `dw` for Abyss, `sw` for Special Overworld, or `all` for IDs free across the entire game. The match is by ID, so use the intersection of the two lists if the project's bound checkout differs from the Build compiler. The JSON includes the saved ROM hash and the active storage mode.

```sh
python3 Scripts/Overworld/abyss_tile16_manager.py unused \
  --rom "$bundle/rom" --project "$bundle/project.yaze" \
  --asm-root "$compiler" --z3ed "$HOME/.local/yaze/dev/current/z3ed" \
  --world lw --json
```

Set `bundle` to your private project bundle and `compiler` to the corresponding source checkout. Rerun with the second source if needed. Choose from `free_ids`. The census accounts for all 192 page grids, overlays, ASM references, named interactive tiles, pin ledgers, and the compiler and project formation presets. It reserves every formation ID conservatively across both banks. Light + Special also reserves IDs held by page overrides. A tile missing from the current area's palette of used tiles can still have users elsewhere.

The tested private project uses OOST's **copy** layout. To prepare an unsplit editable copy, `migrate-world1 --layout copy` (for Eon Abyss `$64:C000/$67:C000`) or `migrate-world2 --layout copy` (for Special Overworld `$21:C000/$24:C000`) on the same script reports a dry run. Its `--write --out <new-file>` form creates the migrated input. Keep the original and pair the copy with the compiler that preserves the 16 KiB half-banks and routes runtime reads to them. Point the private project at the new input before authoring.

## Paint and check the result in Yaze

1. Open the destination map in **Overworld**, then select your ID in **Tile16 Editor**. Select tile-ID ordering when pasting a range of definitions. Check the selected map and world. The editor shows **[Global]** for a bank definition, or **[Map $xx Override]** for an existing physical-page override. The Doors inspector's animation-frame character control targets the shared bank. Use Tile16 Editor for an Abyss definition.
2. Assemble the four quadrants from the area's loaded characters or copy an existing definition as a starting point. Inspect it with the actual map palette. A free definition gives you another arrangement of loaded art. New pixel art needs room in a graphics sheet, and its palette and VRAM slot must be available on each destination map.
3. Paint the intended cells. On a special page, editing an existing override affects every placement of that ID on the page. To add new override rows, use the native-source import for the selected physical pages. Include each selected page's retained rows and grids in the export. Preview the import before applying it. The compact Tile16 Editor edits an existing row.
4. **Save**, close and reopen the project. Check the stamp, its neighbors, and a map that uses the same ID in the other bank. Choose **Project Build**, then **Test**. Walk to the tile and across the screen boundary. Check footsteps or blocking and any relevant item, door, liftable object or overlay. Graphics sheets and palettes may change at a seam. For an editor/game image comparison, select the overlay state visible in gameplay.
5. Rerun the census on the saved result before choosing the next ID. Keep the previous editable ROM and its corresponding Run output together until you have checked the result.

## Measured private example

On saved input `050f30b7`, one Light + Special definition at `$407` supplies both Wayward and the ferry. Three stamps consumed one definition. Native `$43/$46/$56` in the Abyss retained the original `$407`. After that expenditure, the two source inventories agreed on **471 Light + Special IDs**, **2,609 Abyss IDs** and **17 IDs free in both**. The 17 are included in each bank's count. They are bankwide figures for this saved project.

Wayward originally used 157, 161, 153 and 174 distinct IDs on its four pages, 347 across the village. The stamped pages use 158, 161, 154 and 174. The 192-page project uses 410 of 1,024 Record 413 source rows on ten special pages, leaving 614 rows shared across the special world. Each row associates one existing ID on one page with four quadrant words. At Build time each physical page or supported overlay context can encode up to 255 distinct resident display rows. Identical display words can share a row in the supported revision-5 overflow case. New shapes still have to fit the loaded graphics and resident storage.
