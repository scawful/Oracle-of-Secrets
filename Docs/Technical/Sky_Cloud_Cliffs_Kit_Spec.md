# Unified Sky Islands 3BPP Graphics Kit Specification (`$DF-$E2`, `$EA`, `$FD`, `$FE`)

Technical specification for the canonical unified Oracle of Secrets World-2 (`Special`) Sky Islands 3BPP tileset kit: Minish Cap Cloud-Cradled Cliffs (`$DF`), Loomi Sky Village (`$E0`), Wind Tribe Temple & Basin (`$E1`), Aether Spire Snow-Cliff Cloud Skirts (`$E2`), Monumental 2-Tier Grand-Stair Aeranima Tower (`$EA/$FD/$FE`), Clean Capcom `$8C` Sanctuary helpers, Bank `$45` dual-state overworld palettes, Tile16 allocation, zero-ASM collision layout, and Yaze round-trip workflow.

## 1. Gate 1 Live ROM Forensic Audit (`base_rom.sfc`)

Audited across all 8 Sky maps (`$84-$87, $8C-$8F`) plus `$94` against all 192 physical maps in `base_rom.sfc` (SHA-256 `7338991eab87282ade989dbfa6eb64ed240fd41c2b175735c9fecb3a61061b58`):

| Live Tile16 | Sky Uses | Non-Sky Uses | Defect Found on Live ROM | Kit Resolution |
|---|---|---|---|---|
| `$7FF` | 10 (`$8C-$8F`) | 0 | Broken outer NE cliff lip (`s1[$31]` dark hook w/ wrong pal) | Fixed in-place (`[0x1CB6, 0x1CB6, 0x0C6F, 0x0C6E]`, exact H-mirror of `$166`) |
| `$16E` | 2 (`$87`) | 0 | Broken outer NE cliff lip on `$87` snow cliffs | Fixed in-place (`[0x1CB6, 0x1CB6, 0x0C6F, 0x0C6E]`) |
| `$8CE` | 8 (`$8C-$8F`) | 0 | Broken outer NE cliff corner below `$7FF` | Fixed in-place (`[0x0C77, 0xCC72, 0x4C4D, 0x4C4E]`, exact H-mirror of `$801`) |
| `$8DC` | 15 (`$8C/$8D/$8F`) | 0 | Broken inner SW/SE corner (brown triangle + green V; unmirrored on SE corners) | `$8DC` fixed in-place as inner-SW (`Row 3 HI`); `MC_CLF_IN_SE` (`$C04`) provides H-mirrored inner-SE |
| `$8F4` | 6 (`$8D/$8E/$8F`) | 0 | Broken inner NE corner (cyan slash `s2:$EC[$23]` + dark loop `$F1[$33-$35]`); all 6/6 live placements sit at `U=$8D7, R=$87A, L=$8D6, D=$8D6` | `$8F4` fixed in-place as pixel-exact inner-NE (cliff pocket in TR quad only, `Row 3 HI`); `MC_CLF_IN_NE` (`$C05`) provides exact H-flip |
| `$46E/$47F/$529` | 130 (`$87, $8C-$8F`) | 0 | Flat brown cut-off cliff bottoms hovering over bare blue sky | Replaced with `$DF` (`MC_CLF_CLD_*` + `MC_CLD_BELLY_*`) and `$E2` (`SPIRE_CLF_CLD_*` + `SPIRE_CLD_BELLY_*`) scalloped Minish Cap cumulus skirts |
| `$87` legacy grey church tower | `$87` (`178` exclusive Tile16s) | 0 | Old blocky grey Seph church tower + mismatched stairs | Replaced with `12×18` Monumental 2-Tier Elevated-Entrance Grand-Stair Aeranima Tower (`$EA/$FD/$FE`, `168/175` HI chars, `151` tower + `4` `TR87_*` helpers) + dual-state Unbeaten Purple (`$27/$28`) ↔ Beaten Royal Gold (`$29/$2A`) |

**Reclaimed / Protected Ranges:**
- **`$87`-Exclusive Reclaimable Pool (`178` Tile16s):** Verified `tile16_maps[t] == {0x87}`, `0` pins, `0` overlays, `0` retained Turtle-Rock tiles, `0` `$D28-$D36`, `0` `$EB1-$ED7`. All `160` unified Aeranima (`155`) + `$8C` helper (`5`) Tile16s allocate strictly from this pool, consuming **0** of the 64 free global Tile16s reserved for Korok Cove & Shrine of Wisdom.
- **Strictly Untouched:** `$D28-$D36` (Map `$0F`), `$EB1-$EBC` (graves/lava), `$EBD-$ED7` (live `$8C` Capcom sanctuary on `gF1.txt`), `Data/tile16_pins.json` (`324` pins), `overlay` pins (`252`), locked `$8E/$8F` bridge end art (`$8E x=22..31, y=13..18` & `$8F x=0..3, y=13..18`), `pset $0F` (preserved for `$94`), Bank `$2B` (`0 B`), Bank `$47` (`0 B`).

## 2. OOSG World-2 Sheet Allocation (`$DF-$E2`, `$EA`, `$FD`, `$FE`)

All 7 sheets live in `Data/graphics/sky_overworld/` as Yaze-editable indexed Mode `P` PNGs (`128×40` with bottom 8px swatch strip), canonical 3BPP `.txt`, and `.pal` companion swatches (`$E3` and `$F6` remain free in World 2 alongside Korok `$E8/$E9` and Wisdom `$F3/$F4`):

| Sheet | Slot & Priority | Chars Used | Target Sky Maps | Preserved / Safety Invariants |
|---|---|---|---|---|
| `$DF` (`gDF`) | Slot 3 HIGH | `48/64` | `$84-$86, $8C-$8F` | Preserves all 9 `gED.txt` Wind Tribe Ramp B locals (`$08,$0D,$1A,$22,$25,$27,$29,$30,$3C`); packs cloud-cradled cliff skirts, cumulus bellies, sculpted clouds, inner corners (`$8DC/$8F4`), sky bridges, and `SKY8C_SLIM_BOLLARD`. |
| `$E0` (`gE0`) | Slot 4 HIGH | `58/64` | `$86` (Loomi Village) | 3-color `4×4` Spotted Mushroom Cottages (Azure/Coral/Mint), `3×3` Glazed Ceramic Pot House, `2×2` Minish Clovers, Sky-Blossom Bushes, Stepping Path, Fence, Signpost. Exact `$86` grass green (`0x2669`) at idx `5` eliminates CGRAM[0] boxes. |
| `$E1` (`gE1`) | Slot 4 HIGH | `52/64` | `$84+$85` (Wind Tribe Temple & Basin) | Modular `6×5`/`8×5` Wind Tribe Temple Facade (recessed portal, portholes, pilasters, cloud base), `Wind Shrine.gif` stepped sandstone basin rim & `$22` stairs, paved plaza, `1×2` pillars, `2×2` glowing Wind Altar. |
| `$E2` (`gE2`) | Slot 7 LOW | `59/64` | `$87` (Aether Spire) | Copies `gF1.txt` `$00..$1F` verbatim (`anim=$59` runtime DMA guard), preserves `$23` void & `$27` snow, packs snow-cliff cloud skirts + bellies + south stairs strictly into `$20..$3F`. |
| `$EA` (`gEA`) | Slot 3 HIGH | `57/64` | `$87` (Aeranima Tower Bank A) | Preserves all 10 retained `$87` Turtle-Rock `gED.txt` locals (`12,29,31,36,42,44,47,50,51,61`) verbatim; packs Aeranima Tower HI chars (`walk=5, solid=61, upper=102` across `$EA/$FD/$FE`, `7` HI chars free). |
| `$FD` (`gFD`) | Slot 4 HIGH | `64/64` | `$87` (Aeranima Tower Bank B) | Dedicated `$87`-only HI sheet packing Aeranima Tower walls, balconies, turrets, crown & grand staircase (`36,388/36,388` px bit-exact round-trip proof). |
| `$FE` (`gFE`) | Slot 5 HIGH | `64/64` | `$87` (Aeranima Tower Bank C) | Preserves all 7 retained `$87` Turtle-Rock `gEF.txt` locals (`18,20,23,24,25,26,62`) verbatim; packs remaining Aeranima Tower HI chars. |

### Ready-to-Merge `Data/graphics/source_sprite_sheets.json` Entries

> **Merge Dependency:** Register these World-2 entries ONLY after merging `@gfx-expansion`'s disjoint-world `_w2` disambiguation (`sky-swarm/gfx-expansion-20261122 @ 55cdb0ec`). World-2 `$DF-$E2`, `$EA`, `$FD`, `$FE` have zero collision with World-0/1 `snow_ruins` or World-3 `kits.asm`.

```json
[
  {"sheet": "0xDF", "worlds": [2], "source": "Data/graphics/sky_overworld/gDF.txt", "editable_png": "Data/graphics/sky_overworld/gDF_editable.png", "palette": "Data/graphics/sky_overworld/gDF.pal"},
  {"sheet": "0xE0", "worlds": [2], "source": "Data/graphics/sky_overworld/gE0.txt", "editable_png": "Data/graphics/sky_overworld/gE0_editable.png", "palette": "Data/graphics/sky_overworld/gE0.pal"},
  {"sheet": "0xE1", "worlds": [2], "source": "Data/graphics/sky_overworld/gE1.txt", "editable_png": "Data/graphics/sky_overworld/gE1_editable.png", "palette": "Data/graphics/sky_overworld/gE1.pal"},
  {"sheet": "0xE2", "worlds": [2], "source": "Data/graphics/sky_overworld/gE2.txt", "editable_png": "Data/graphics/sky_overworld/gE2_editable.png", "palette": "Data/graphics/sky_overworld/gE2.pal"},
  {"sheet": "0xEA", "worlds": [2], "source": "Data/graphics/sky_overworld/gEA.txt", "editable_png": "Data/graphics/sky_overworld/gEA_editable.png", "palette": "Data/graphics/sky_overworld/gEA.pal"},
  {"sheet": "0xFD", "worlds": [2], "source": "Data/graphics/sky_overworld/gFD.txt", "editable_png": "Data/graphics/sky_overworld/gFD_editable.png", "palette": "Data/graphics/sky_overworld/gFD.pal"},
  {"sheet": "0xFE", "worlds": [2], "source": "Data/graphics/sky_overworld/gFE.txt", "editable_png": "Data/graphics/sky_overworld/gFE_editable.png", "palette": "Data/graphics/sky_overworld/gFE.pal"}
]
```

## 3. Bank `$45` Hardware Palettes & `$87` Dual-State Wiring

Base addresses: `Main $06..` at PC `0x22F400` (`70 B` = 5 rows × 7 words); `Aux $14..` at PC `0x22F900` (`42 B` = 3 rows × 7 words); `palette_set` table at PC `0x075504` (`31` valid slots `$00..$1E`; `$1F` hits sprite pal `$075580`).

| Profile | Target Maps | Bank `$45` / `pset` | Exact ROM PCs | Hardware Purpose |
|---|---|---|---|---|
| Causeway | `$8C-$8F` | `Aux1 $17` R3/R4 HI, `pset $0E` | `0x22F98C`, `0x22F99A` | Row 3 HI Grass-Cliff Corners (`$8DC/$8F4`); Row 4 HI Cloud-Cliff Merge + `$8C` Slim Bollard. |
| Loomi Village | `$86` | `Main $08`, `Aux1 $20`, `Aux2 $21`, `pset $15` | `0x22F48C`, `0x22FAF8`, `0x22FB22` | Azure/Coral/Mint Loomi ramps with exact `$86` grass green (`0x2669`) at idx 5. |
| Wind Tribe Temple | `$84+$85` | `Main $09`, `Aux1 $22`, `Aux2 $23`, `pset $0D` | `0x22F4D2`, `0x22FB4C`, `0x22FB76` | Snow-white cliff rims + Sandstone Temple, Plaza Stone/Azure Altar, Basin Moss. |
| `$87` Shared Snow Skirt | `$87` (`$94` safe) | `Main $07` word 20 (`Row 4 LO` idx 7) | `0x22F46E` | Upgrades 0-use word `0x21AF` -> `0x7ECF` (`#7BB4FF`) cerulean cloud shadow beneath snow cliffs. |
| `$87` Unbeaten Purple | `$87` (default) | `Aux1 $27`, `Aux2 $28`, **`pset $19`** (`0/192` users) | `0x22FC1E`, `0x22FC48`, `0x075568` | Abyssal Aether Bleed twilight-purple Aeranima Tower (preserves `Row 6 HI` slate path, `0x7BDC` snow, ALTTP clouds `0x7F37`/`0x7FFF`). |
| `$87` Beaten Gold | `$87` (post-D8 ASM swap) | `Aux1 $29`, `Aux2 $2A` (`$0AB4/#$29, $0AB5/#$2A`) | `0x22FC72`, `0x22FC9C` | Cleansed Royal Gold & Azure Aeranima Tower using exact same `$EA/$FD/$FE` 3BPP sheets (`pset $0F` stays untouched for `$94`). |

## 4. Clean Capcom `$8C` Sanctuary Assets

- **Live Native Tiles (0 extra chars/Tile16s):** `0xEBD..0xECE` (billowing Capcom cloud-cliff rims & ripples on `gF1.txt`), `0xECF..0xED7` (`SKY8C_WARP_HOLE_3x3` Cloud-Drop Warp Hole returning to Garrison `$83 (16,13)`), `0xECB` (native bollard), `0xDA7..0xDAA` (Note Wind Crest), `0xDBA/0xDBB` (golden bridge).
- **Added Kit Helpers (reclaimed from `$87`-excl pool):** `SKY8C_SLIM_BOLLARD` (`$DF` Row 4 HI, literal Capcom 2px stake from `Home of the Wind Tribe.png (10,13)`) and `SKY8C_WARP_HOLE_2x2` (`4` zero-new-char Tile16s from `0xECF`/`0xED3`).

## 5. Commands

```bash
# Regenerate all 7 sheets ($DF-$E2,$EA,$FD,$FE), editable PNGs, .pal files & catalog JSON
python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py

# Round-trip edits from Yaze/Aseprite g*_editable.png back into .txt + catalog, or verify parity
python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py --from-png
python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py --check

# Apply & verify on private scratch ROM copies (refuses Roms/, .yazeproj/, DevBuilds/, base_rom.sfc w/ rc=3)
python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_unbeaten.sfc --inject-bank23-preview
python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_beaten.sfc --inject-bank23-preview --beaten-87
python3 Scripts/Generate/install_sky_cloud_cliffs_kit.py --rom /tmp/sky_unbeaten.sfc --check
```
