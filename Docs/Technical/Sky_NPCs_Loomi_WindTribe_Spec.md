# Sky Islands NPCs: The Loomi (`$F7`) & The Wind Tribe (`$F8`) — Technical & OAM Integration Spec

**Status:** Preview-first Yaze-editable 3BPP packs + prototype ASM committed on `sky-swarm/sky-sprites-20261122` (0 B Bank `$2B` delta, zero live ROM/master writes). Ready for visual sign-off and OOSG integration once `@gfx-expansion` (`55cdb0ec`) lands disjoint-world `sheet_overrides.py` disambiguation.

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

## 4. Post-Approval Integration Checklist
1. Merge `@gfx-expansion` (`55cdb0ec`) so `sheet_overrides.py` supports disjoint-world `_w23` naming alongside W1 Windmill `$F7/$F8`.
2. Add two entries to `Data/graphics/source_sprite_sheets.json`:
   - `{"global_sheet": "0xF7", "source": "sprites/gF7_loomi.txt", "worlds": [2, 3], "decoded_sha256": "<sha256 of gF7_loomi_yaze_3bpp.bin>", ...}`
   - `{"global_sheet": "0xF8", "source": "sprites/gF8_wind_tribe.txt", "worlds": [2, 3], "decoded_sha256": "<sha256 of gF8_wind_tribe_yaze_3bpp.bin>", ...}`
3. Add `$2F Sprite_Loomi` and `$3E Sprite_WindTribe` to `Sprites/registry.csv`, regenerate `Sprites/sprite_registry_ids.asm`, include `sky_loomi.asm` + `sky_wind_tribe.asm` in Bank `$30`/`$31`/`$32` (0 B Bank `$2B`), and add slot rules (`slot 1: {0xF7}`, `slot 2: {0xF8}`) to `Scripts/Build/check_sprite_sheet_compat.py`.
4. Bind `OW $3E/$3F` and `UW $7B/$7C` in `$00DB57` + `SprPal $01` on Sky maps `$84-$86, $8D-$8E`.
5. Yaze editing workflow: edit `gF7_loomi_editable.png` / `gF8_wind_tribe_editable.png` (or Yaze Scratch Pad `*_yaze_4bpp.bin`) and run `python3 Scripts/Generate/sync_yaze_editable_art.py --import sky_loomi --from-png` (or `--from-yaze-4bpp`), followed by `sync_yaze_editable_art.py --check`.
