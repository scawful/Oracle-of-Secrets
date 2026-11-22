# Sky Cloud Cliffs, Wind Tribe Temple & Loomi Village Graphics Kit Specification

Technical specification for the Oracle of Secrets World-2 (`Special`) Sky Islands 3BPP tileset kit (`$DF-$E2`), Bank `$45` overworld palette assignments, Tile16 catalog, zero-ASM collision layout, and Yaze round-trip workflow.

## 1. Gate 1 Live ROM Forensic Audit (`base_rom.sfc`)

Audited across all 8 Sky maps (`$84-$87, $8C-$8F`) plus `$94` against all 192 physical maps in `base_rom.sfc` (SHA-256 `7338991eab87282ade989dbfa6eb64ed240fd41c2b175735c9fecb3a61061b58`):

| Live Tile16 | Sky Uses | Non-Sky Uses | Defect Found on Live ROM | Kit Resolution |
|---|---|---|---|---|
| `$7FF` | 10 (`$8C-$8F`) | 0 | Broken outer NE cliff lip (`s1[$31]` dark hook w/ wrong pal) | Fixed in-place (`[0x1CB6, 0x1CB6, 0x0C6F, 0x0C6E]`, exact H-mirror of `$166`) |
| `$16E` | 2 (`$87`) | 0 | Broken outer NE cliff lip on Aether Spire snow cliffs | Fixed in-place (`[0x1CB6, 0x1CB6, 0x0C6F, 0x0C6E]`) |
| `$8CE` | 8 (`$8C-$8F`) | 0 | Broken outer NE cliff corner below `$7FF` | Fixed in-place (`[0x0C77, 0xCC72, 0x4C4D, 0x4C4E]`, exact H-mirror of `$801`) |
| `$8DC` | 15 (`$8C/$8D/$8F`) | 0 | Broken inner SW/SE corner (ugly brown triangle + green V; used unmirrored on right-turning SE corners) | `$8DC` fixed in-place as inner-SW (`Row 3 HI`); new `MC_CLF_IN_SE` (`$C04`) provides H-mirrored inner-SE |
| `$8F4` | 6 (`$8D/$8E/$8F`) | 0 | Broken inner NE corner (cyan slash `s2:$EC[$23]` + dark loop `$F1[$33-$35]`); all 6/6 live placements sit at `U=$8D7, R=$87A, L=$8D6, D=$8D6` | `$8F4` fixed in-place as pixel-exact inner-NE (cliff pocket in TR quad only, `Row 3 HI`); `MC_CLF_IN_NE` (`$C05`) provides H-mirror for top-left inner corners |
| `$46E/$47F/$529` | 130 (`$87, $8C-$8F`) | 0 | Flat brown cut-off cliff bottoms hovering over bare blue sky | Replaced on Sky maps with `$DF` (`MC_CLF_CLD_*` + `MC_CLD_BELLY_*`) and `$E2` (`SPIRE_CLF_CLD_*` + `SPIRE_CLD_BELLY_*`) scalloped Minish Cap cumulus skirts |
| `$87` stairs (`x=14..17, y=24..31`) | `$87` | — | Mismatched grey stubs `$3CE/$3DF/$421`, bare floating gold bars `$CE7-$CE9`, stray `$EC1` snow bar at `$8F y=0`, stray rocks/grass at `(11,5)` & `(11,10)` | New `$E2` `SPIRE_GRAND_STAIRS_4x8` (cool slate balustrades `Row 5 LO` + warm golden sandstone steps `Row 7 HI`) flowing seamlessly into `$8F y=0` |

**Reclaimed / Protected Ranges Never Touched:**
- **Tile16 `$D28-$D36` (15 tiles):** Reclaimed by Light World Map `$0F` — strictly untouched.
- **Tile16 `$EB1-$EBC` & `Data/tile16_pins.json` (`324` pins) & overlay Tile16s (`252`):** Strictly untouched; all `149` new kit Tile16s allocate strictly from the verified `166`-entry global free pool.
- **Locked Boundary (`$8E/$8F` Bridge End Art):** `$8E (x=22..31, y=13..18)` and `$8F (x=0..3, y=13..18)` are untouched.
- **Bank `$2B` & Bank `$47`:** `0 B` delta.

## 2. OOSG World-2 Sheet Allocation (`$DF-$E2`)

All four sheets live in `Data/graphics/sky_overworld/` as Yaze-editable indexed PNGs (`128×40` with bottom 8px palette swatch strip), canonical 3BPP hex `.txt`, and `.pal` swatch palettes:

| Sheet | Slot & Priority | Chars Used | Target Sky Maps | Preserved / Safety Invariants |
|---|---|---|---|---|
| `$DF` (`gDF`) | Slot 3 HIGH | `46/64` | `$84-$86, $8C-$8F` | Preserves all 9 `gED.txt` Wind Tribe Ramp B locals (`$08,$0D,$1A,$22,$25,$27,$29,$30,$3C`); packs cloud-cradled cliff skirts, cumulus bellies, sculpted clouds, inner corners (`$8DC/$8F4`), and vertical/horizontal sky bridges. |
| `$E0` (`gE0`) | Slot 4 HIGH | `58/64` | `$86` (Loomi Village) | Packs 3-color `4×4` Spotted Mushroom Cottages (Azure/Coral/Mint), `3×3` Glazed Ceramic Pot House, `2×2` Minish 4-Leaf Clovers, Sky-Blossom Bushes, Stepping Path, Fence, and Signpost. Index `5 = 0x2669` (`#4A9C4A` exact `$86` grass) eliminates all SNES BG2 CGRAM[0] sky-blue boxes. |
| `$E1` (`gE1`) | Slot 4 HIGH | `52/64` | `$84+$85` (Wind Tribe Temple & Basin) | Packs Capcom modular `6×5`/`8×5` Wind Tribe Temple Facade (recessed `2×2` portal, portholes, pilasters, cloud base), `Wind Shrine.gif` stepped sandstone basin rim (`NW/N/NE/W/E/SW/S/SE`) & `$22` stairs, paved plaza, `1×2` ruin pillars, and `2×2` glowing azure Wind Altar. |
| `$E2` (`gE2`) | Slot 7 LOW | `59/64` | `$87` (Aether Spire) | Copies `gF1.txt` `$00..$1F` verbatim (`anim=$59` runtime DMA guard), preserves `$23` void pit and `$27` snow ground, and packs snow-cliff cloud skirts + cumulus bellies + `4×8` Aether Spire Grand Stairs strictly into static `$20..$3F`. |

### Ready-to-Merge `Data/graphics/source_sprite_sheets.json` Entries

> **Merge Dependency:** World-3 (D4) already uses sheet IDs `$DF-$E2`. Register these World-2 entries in `Data/graphics/source_sprite_sheets.json` ONLY after merging `@gfx-expansion`'s disjoint-world filename disambiguation (`sky-swarm/gfx-expansion-20261122 @ 55cdb0ec`, `_w2` suffix).

```json
{
  "sheet": "0xDF",
  "worlds": [2],
  "source": "Data/graphics/sky_overworld/gDF.txt",
  "editable_png": "Data/graphics/sky_overworld/gDF_editable.png",
  "palette": "Data/graphics/sky_overworld/gDF.pal",
  "description": "Sky Overworld Minish Cap cloud-cradled cliffs, inner corners, cumulus bellies & sky bridges (Slot 3)"
},
{
  "sheet": "0xE0",
  "worlds": [2],
  "source": "Data/graphics/sky_overworld/gE0.txt",
  "editable_png": "Data/graphics/sky_overworld/gE0_editable.png",
  "palette": "Data/graphics/sky_overworld/gE0.pal",
  "description": "Sky Overworld Loomi Village cottages, pot house, clovers & garden props (Map $86 Slot 4)"
},
{
  "sheet": "0xE1",
  "worlds": [2],
  "source": "Data/graphics/sky_overworld/gE1.txt",
  "editable_png": "Data/graphics/sky_overworld/gE1_editable.png",
  "palette": "Data/graphics/sky_overworld/gE1.pal",
  "description": "Sky Overworld Wind Tribe Temple facade, stepped basin, pillars & Wind Altar (Maps $84/$85 Slot 4)"
},
{
  "sheet": "0xE2",
  "worlds": [2],
  "source": "Data/graphics/sky_overworld/gE2.txt",
  "editable_png": "Data/graphics/sky_overworld/gE2_editable.png",
  "palette": "Data/graphics/sky_overworld/gE2.pal",
  "description": "Sky Overworld Aether Spire grand stairs & snow-cliff cloud skirts (Map $87 Slot 7, anim=$59 safe)"
}
```

## 3. Bank `$45` Hardware Palette Layout (Sky-Exclusive, Zero Row 0/1 HUD Usage)

Base addresses: `Main $06..` at PC `0x22F400` (`70 B` = 5 rows × 7 words, CGRAM Rows 2..6 LO); `Aux $14..` at PC `0x22F900` (`42 B` = 3 rows × 7 words, CGRAM Rows 2..4 HI for Aux1 / Rows 5..7 HI for Aux2).

| Palette Profile | Target Maps | Bank `$45` Entries | Exact ROM PCs | Hardware Purpose |
|---|---|---|---|---|
| Causeway | `$8C-$8F` | `Aux1 $17` (Rows 3..4 HI patched) | `0x22F98C`, `0x22F99A` | Replaces 0-use slots: Row 3 HI = Grass-Cliff Corners (`$8DC/$8F4`); Row 4 HI = Cloud-Cliff Merge (brown cliff + ice-blue `$7ECF` + pure white `$7FFF`). |
| Aether Spire | `$87` (`$94` safe) | `Main $07` word 26 (`Row 5 LO` idx 6) | `0x22F47A` | Patches 0-use word to `$7ECF` ice-blue for snow-cliff cumulus skirts; preserves `Row 5 LO` cool slate curbs & `Aux2 $1F Row 7 HI` golden treads. |
| Loomi Village | `$86` | `Main $08`, `Aux1 $20`, `Aux2 $21` (`pset $15`) | `0x22F48C`, `0x22FAF8`, `0x22FB22` | Clones `$8C-$8F` grass + cloud-cliff skirts; `Aux2 $21` Rows 5/6/7 HI hold Azure/Coral/Mint Loomi ramps with exact `$86` grass green (`0x2669`) at index 5. |
| Wind Tribe Temple | `$84+$85` | `Main $09`, `Aux1 $22`, `Aux2 $23` (`pset $0D`) | `0x22F4D2`, `0x22FB4C`, `0x22FB76` | Snow-white cloud cliff rims in `Main $09`; `Aux2 $23` Rows 5/6/7 HI hold Golden Sandstone Temple, Plaza Stone & Azure Altar, and Stepped Basin Moss. |

## 4. Zero-ASM Collision Alignment (`Overworld/sky_tile_types.asm`)

Every 8×8 character in `$DF` (Slot 3, `$140..$17F`), `$E0`/`$E1` (Slot 4, `$180..$1BF`), and `$E2` (Slot 7 static `$20..$3F`, `$1E0..$1FF`) is packed onto native matching collision slots in both `SkyTileTypes` and `SkyTileTypes_WestLanding`:
- **`$00` (Walkable):** Grass transitions, cumulus belly puffs, cottage upper roofs (`ry=0` depth), doorway thresholds, stepping path, paved plaza, stairs landing, sky bridge deck.
- **`$01/$02` (Solid):** All cliff walls, cloud-cradled cliff bottom skirts, cottage lower walls/sides, giant Minish clover bushes (`$02`), blossom bushes, temple walls/columns, basin rim walls, pillars, fences, signpost, grand stair balustrades.
- **`$20` (Cloud Void Pit):** Preserved on `$E2` local `$23`.
- **`$22` (Stairs):** Wind Tribe basin steps (`$E1`) and Aether Spire Grand Stairs treads (`$E2`).

## 5. Authoring, Round-Trip & Reversible Installation Commands

```bash
# Regenerate all 4 sheets, editable PNGs, .pal files & catalog JSON from Capcom donors
python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py

# Round-trip edits made in Yaze/Aseprite on g{DF,E0,E1,E2}_editable.png back into .txt + catalog
python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py --from-png

# Verify bit-exact parity across PNG <-> .txt <-> .pal <-> catalog JSON
python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py --check

# Dry-run, apply (with optional Bank $23 preview sheet injection), and verify on a scratch ROM copy
# (Refuses live .yazeproj/rom, Roms/, DevBuilds/ with exit code 3)
python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_preview.sfc --dry-run
python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_preview.sfc --inject-bank23-preview
python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_preview.sfc --check
```
