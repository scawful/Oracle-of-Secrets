# Sky Islands NPCs: The Loomi (`$F7`) & The Wind Tribe (`$F8`) — Technical & OAM Integration Spec

**Status:** Phase 2 runtime ASM + registry + reversible placement stager + live LakeSNES S-PPU hardware proof committed on `sky-swarm/sky-sprites-20261122` (`0 B` Bank `$2B` delta, Bank `$32` free space `2,556 B`, zero live ROM/master writes, Bank `$5D` Graveyard sheets 8,192/8,192 bit-identical).

---

## 1. Gate-1 Literal Capcom Donor Inventory

| Culture | Literal Donor Source | Audited Pixel Crops | Notes |
|---|---|---|---|
| **The Loomi** | `Sprites/Project Files/Minish.png` (identical to `mc_townminish.gif`) | Blue Picori Down `(609,79..625,105)`, Down Walk `(560,112..575,142)`, Up `(441,82..456,104)`, Up Walk `(465,82..480,104)`, Side Idle `(536,80..554,104)`, Side Walk `(677,149..694,177)`, Elder Gentari `(84,243..99,270)` & Wave `(113,243..130,270)` sky-recolored, Feather Picori tip `(464,2..478,18)` + taper `(467,41..475,49)` + Picori `(476,41..492,65)` | Paired with scawful-locked v8 (`decisions.org:5865,5901`) compact `22×11` ALTTP cumulus cloud puffs (`LW SP2`). |
| **The Wind Tribe** | `ReferenceLibrary/.../Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Home of the Wind Tribe.png` | Gregal D `(1174,418..1190,446)`, S `(1196,418..1210,446)`, U `(1241,418..1256,447)`; Hailey D `(1175,459..1190,487)`, S `(1220,458..1234,486)`, U `(1198,459..1213,487)`; Siroc D `(1095,460..1117,487)` w/ staff; Scholar D `(1123,495..1139,526)` | **Gate-1 audit finding:** `GBAPeople.png` rows 2–3 are Wind Waker Rito (beaks & white wings), NOT Minish Cap Wind Tribe; `Home of the Wind Tribe.png` (plus `MinishNPCs.png` Gregal) holds the authentic Capcom Wind Tribe cast. GBA floor shadow `(72,80,0)` stripped cleanly for native `Sprite_DrawShadow`. |

---

## 2. OOSG v1 Sheet, Spriteset & Palette Allocation (Aligned with `#7/#10/#12/#14`)

| Sheet | Global ID | Spr-Rel (`-$73`) | Worlds | VRAM Slot | Source & Yaze-Editable Bundle |
|---|---|---|---|---|---|
| **The Loomi** | **`$F7`** | **`$84`** | `[2, 3]` | **Slot 1 (`$40-$7F`)** | `Data/graphics/sprites/gF7_loomi.{txt, _editable.png, _yaze_3bpp.bin, _yaze_4bpp.bin, _yaze_palette.pal}` (+ `sp3_pink`, `sp6_gold`, `sp5_green`, `sp2_cloud` `.pal`) |
| **The Wind Tribe** | **`$F8`** | **`$85`** | `[2, 3]` | **Slot 2 (`$80-$BF`)** | `Data/graphics/sprites/gF8_wind_tribe.{txt, _editable.png, _yaze_3bpp.bin, _yaze_4bpp.bin, _yaze_palette.pal}` |

### Spritesets (`$00DB57`) — Zero Farore / Zero NightPoe Collisions
All four Sky NPC spritesets share the exact same 4-slot assignment so **Loomi (`Slot 1`), Wind Tribe (`Slot 2`), Farore (`Slot 3 $B5`), and NightPoe (`Slot 3 tail $EC/$EE`)** can coexist on every Sky Island and Sky Interior simultaneously:

| Spriteset ID | Scope | Target Maps / Rooms | Raw Bytes (`$00DB57`) | Global Sheets |
|---|---|---|---|---|
| **`$3E`** | Overworld | `$86` Loomi Village, `$8D` / `$8E` Cloud-Rider Hubs | `3D 84 85 42` | `$B0, $F7, $F8, $B5` |
| **`$3F`** | Overworld | `$84+$85` Dedicated Wind Tribe Temple Island | `3D 84 85 42` | `$B0, $F7, $F8, $B5` |
| **`$7B`** (hdr `$3B`) | Underworld | Room **`$00F7`** Wind Tribe Temple 1F (+ optional `$0065` 2F) | `3D 84 85 42` | `$B0, $F7, $F8, $B5` |
| **`$7C`** (hdr `$3C`) | Underworld | OOSR `$0129-$012D` Loomi Homes Interiors | `3D 84 85 42` | `$B0, $F7, $F8, $B5` |

### Hardware Palette Map (`OW SprPal $01` + Universal `LW SP2/SP3/SP4`, 0 B Custom Palette DMA)
Verified byte-for-byte against `base_rom.sfc` (`$1BD218` LW Global & `$1BD4E0` Aux3):
- **`LW SP4` (`$08`, Universal):** Sky-Blue Loomi, Sky Elder Gentari, and **ALL Wind Tribe NPCs** (Gregal, Hailey, Siroc, Scholar — identical outdoors Day/Night and indoors in Room `$00F7`!).
- **`LW SP3` (`$06`, Universal):** Dawn-Pink / Rose Loomi (`0` extra VRAM tiles).
- **`LW SP2` (`$04`, Universal):** Pure-white & ice-cyan (`#FFFFFF/#8BD5FF/#7B94FF/#4A52D5`) Lakitu Cumulus Cloud Puff + Giant Sky Feather — keeps clouds snow-white even when a Pink/Gold/Green Loomi rides inside!
- **`SP5 = aux3[$03]` (`$0A`, `SprPal $01`):** Meadow-Green Loomi + **Farore** (Farore's native palette!).
- **`SP6 = aux3[$0A]` (`$0C`, `SprPal $01`):** Sun-Gold Loomi (`0` extra VRAM tiles).

---

## 3. Sprite IDs, Subtypes & OAM Tile Budgets

1. **`$2F` `Sprite_Loomi`** (`Sprites/NPCs/sky_loomi.asm`, `!NbrTiles = $04`, max 5 OAM slots):
   - `$00..$03`: Ground Loomi Villagers (Sky-Blue / Dawn-Pink / Sun-Gold / Meadow-Green; 2 OAM tiles + shadow).
   - `$04..$06`: Lakitu Cloud-Rider Loomi (Sky-Blue / Dawn-Pink / Sun-Gold rider in `SP4/SP3/SP6` + bobbing `+-3 px` cumulus cloud in `SP2`; 3 OAM tiles, no ground shadow).
   - `$07`: Sky Elder Gentari (`SP4`, 2 OAM tiles + shadow, idle + talking wave sleeve).
   - `$08`: Feather-Carrying Sky Loomi (`SP4` Picori + `SP2` giant curved white sky-feather; 4 OAM tiles + shadow).
2. **`$3E` `Sprite_WindTribe`** (`Sprites/NPCs/sky_wind_tribe.asm`, `!NbrTiles = $05`, max 6 OAM slots):
   - `$00`: Elder Gregal (D/U/R/L, 2 OAM tiles + shadow).
   - `$01`: Maiden Hailey (D/U/R/L, 2 OAM tiles + shadow).
   - `$02`: Matriarch Siroc (Staff-Left / Staff-Right mirrored, 5 OAM tiles + shadow).
   - `$03`: Sky Scholar (D/U, 3 OAM tiles + shadow — shares Hailey's Down/Up cloak blocks `$8E/$A4/$A6`).

---

## 4. Phase-2 Runtime Wiring & Reversible Staging (Shipped on Branch)
1. **OOSG v1 Sheet Overrides:** Registered in `Data/graphics/source_sprite_sheets.json` (`0xF7` `sprites/gF7_loomi.txt` + `0xF8` `sprites/gF8_wind_tribe.txt`, `worlds: [2, 3]`, disjoint from W1 Windmill `$F7/$F8`).
2. **Sprite Registry & Bank `$32` Wiring:**
   - `Sprites/registry.csv` -> `Sprites/sprite_registry_ids.asm`, `Data/sprite_catalog.json`, `Docs/Technical/Sprite_Subtype_Catalog.md`: `Sprite_Loomi = $2F` (`!Sub_Loomi_Blue..Feather`, `$00..$08`) & `Sprite_WindTribe = $3E` (`!Sub_WindTribe_Gregal..Scholar`, `$00..$03`).
   - `Sprites/all_sprites.asm`: includes `Sprites/NPCs/sky_loomi.asm` & `Sprites/NPCs/sky_wind_tribe.asm` in Bank `$32` (`0 B` Bank `$2B` delta), gated by `IsAllowedLocation` (`OW $84-$87/$8C-$8F`, `UW $00F7/$0065/$0129-$012D`) for zero vanilla `$2F`/`$3E` regressions.
   - `Scripts/Build/check_sprite_sheet_compat.py`: enforces `0x2F SkyLoomi` (Slot 1 `$F7`) and `0x3E SkyWindTribe` (Slot 2 `$F8`) across both OW & UW scopes.
3. **Reversible ROM Placement Stager (`Scripts/Proposals/stage_sky_npc_placements.py`):**
   - Refuses live `.yazeproj/`, `Roms/`, `DevBuilds/`, and main checkout (exit `3`); supports `--mode apply|revert|check` with compare-and-swap receipt JSON.
   - Programs `$00:DB57` Spritesets `$3E/$3F/$7B/$7C -> [$3D,$84,$85,$42]`, `SW SprGfx` (`$84/$85=$3F`, `$86/$8D/$8E=$3E`), `SW SprPal = $01`, and `Room $00F7` header `spriteset = $3B` (`effective $7B`).
   - Allocates OW sprite lists top-down in Bank `$09` (`0x04D27E..0x04D2B1`, `52 B`, leaving `0x04D233` terminator & low-end `0x04D234..0x04D27D` free for Graveyard/Korok K1; exact `ph0/ph1/ph2` parity):
     - Wide `$84+$85` (stored in `$84`, `$85=$C881`): 6 Wind Tribe NPCs (`$84`: `(15,10)` Gregal, `(12,13)` Scholar, `(19,16)` Hailey; `$85`: `(15,13)` Hailey, `(22,13)` Gregal, `(16,20)` Siroc).
     - `$86` Loomi Sky Village: 8 Loomi NPCs (`(9,11)` Gentari, `(16,14)` Blue, `(20,11)` Feather, `(11,19)` Gold, `(19,20)` Pink, `(15,18)` Green, `(29,15)` Blue Lakitu, `(3,21)` Pink Lakitu).
     - `$8D` West Hub `(10,8)` Blue Lakitu; `$8E` Crossroads `(23,5)` Gold Lakitu.
   - Allocates `Room $00F7` UW sprite list top-down in Bank `$09` (`0x04EC88..0x04EC9B`, `20 B`, strictly above Wave 6 `0x04EABC..0x04EAED` & below `0x04EC9E`): 1 Loomi Emissary `(5,25)` + 5 Wind Tribe NPCs matching `WIND_TRIBE_TEMPLE_ARCHITECTURE.md` Table 2.1.
4. **Yaze Editing Workflow:** Edit `gF7_loomi_editable.png` / `gF8_wind_tribe_editable.png` (or Yaze Scratch Pad `*_yaze_4bpp.bin`) and run `python3 Scripts/Generate/sync_yaze_editable_art.py --import sky_loomi --from-png` (or `--from-yaze-4bpp`), followed by `sync_yaze_editable_art.py --check`.
