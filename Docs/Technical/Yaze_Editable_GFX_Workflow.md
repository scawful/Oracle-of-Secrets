# Unified Yaze-Editable 4BPP Graphics Workflow

Every shipped custom SNES 4BPP sprite sheet in Oracle of Secrets is registered in [`Data/graphics/yaze_editable_manifest.json`](../../Data/graphics/yaze_editable_manifest.json) and managed through one CLI (`Scripts/Generate/sync_yaze_editable_art.py`) built on the shared library `Scripts/Generate/yaze_4bpp_kit.py`.

You never need to touch Python ASCII grids or raw packed DMA bytes to tweak a pixel: every asset provides a **1:1 `128 px`-wide Yaze-editable pair**:
1. **`*_editable.png`** — Indexed 16-color PNG (`tRNS=0`) with live SNES colors and an **8 px bottom 16-swatch palette strip** (works in Aseprite, Pixaki, GIMP, Photoshop, and Yaze **Image Import -> Save 4bpp .bin**).
2. **`*_yaze_4bpp.bin`** — Linear `128 x H` SNES 4BPP binary padded to exact **`2048 B` (`128 x 32` px = 64 tiles)** pages for direct in-place editing in **Yaze -> Graphics Editor -> Scratch Pad**.
3. **`*_yaze_palette.pal`** *(+ companion `*_sp1_palette.pal` for dual-palette assets)* — Exact `32 B` (`16 x uint16` BGR555 LE) SNES palette companion for Yaze / YY-CHR / Mesen2.

For King of Red Lions-specific 12-frame hull/sail window details and `SP-3[9..15]` palette editing, see [KORL_Yaze_Editing_Workflow.md](KORL_Yaze_Editing_Workflow.md).

---

## Registered Custom 4BPP Sheets

| ID | Editable PNG & Yaze 4BPP BIN | Sheet & Scratch Pad Offsets (`bpp=4`, `2048 B`/page) | Palette(s) | Allowed Indices |
|---|---|---|---|---|
| `korl` | `Data/graphics/mounts/korl_editable_sheet.png`<br>`Data/graphics/mounts/korl_yaze_4bpp.bin` | `128x256` (8p): `0x0000` Side Cruise, `0x0800` Side Boost, `0x1000`/`0x1400` Down, `0x1C00`/`0x2000` Up, `0x2800`/`0x3000`/`0x3800` Sails | Custom `SP-3[9..15]` (`korl_yaze_palette.pal`) | `0, 9..15` |
| `feather_flip` | `Data/graphics/editable/feather_flip/feather_flip_editable.png`<br>`Data/graphics/editable/feather_flip/feather_flip_yaze_4bpp.bin` | `128x96` (3p): `0x0000` Down (5), `0x0800` Side (5), `0x1000` Up (5) (`32x16` `[T0\|T1]` poses) | `SP-7` Green Mail (`9..12` auto-tint Blue/Red Mail) | `0..14` |
| `tap_roll` | `Data/graphics/editable/tap_roll/tap_roll_editable.png`<br>`Data/graphics/editable/tap_roll/tap_roll_yaze_4bpp.bin` | `128x96` (3p): `0x0000` Down (7), `0x0800` Side (7), `0x1000` Up (7) (`32x16` `[T0\|T1]` poses) | `SP-7` Green Mail (`9..12` auto-tint Blue/Red Mail) | `0..14` |
| `deku_flower` | `Data/graphics/editable/deku_flower/deku_flower_editable.png`<br>`Data/graphics/editable/deku_flower/deku_flower_yaze_4bpp.bin` | `128x32` (1p): `0x0000` Open Pad Left `16x32` `(0,0)` + Coiled Bud Left `16x32` `(32,0)` | Universal `SP1` | `0..15` |
| `deku_baba` | `Data/graphics/editable/deku_baba/deku_baba_editable.png`<br>`Data/graphics/editable/deku_baba/deku_baba_yaze_4bpp.bin` | `128x64` (2p): `0x0000` Heads, Chins, Stick (**LW SP4**); `0x0800` Bush & Stems (**SP1**) | `LW SP4` (`deku_baba_yaze_palette.pal`) + `SP1` (`deku_baba_sp1_palette.pal`) | `0..15` |
| `great_fairy` | `Data/graphics/editable/great_fairy/great_fairy_editable.png`<br>`Data/graphics/editable/great_fairy/great_fairy_yaze_4bpp.bin` | `128x64` (2p): `0x0000` Top+Mid (`0x0400` Mid+Bot, `0x0800` Bot) for `16x48` F1 `(0,0)` & F2 `(32,0)` | `aux3[$03]` OBJ5 Emerald | `0..7` |
| `gbc_tingle` | `Data/graphics/editable/gbc_tingle/gbc_tingle_editable.png`<br>`Data/graphics/editable/gbc_tingle/gbc_tingle_yaze_4bpp.bin` | `128x64` (2p): `0x0000` 4 assembled `16x24` poses + Sparkles (**DW SP4**); `0x0800` Red Heart Balloon (**SP1**) | `DW SP4` (`gbc_tingle_yaze_palette.pal`) + `SP1` (`gbc_tingle_sp1_palette.pal`) | `0..15` |
| `punching_goron` | `Data/graphics/editable/punching_goron/punching_goron_editable.png`<br>`Data/graphics/editable/punching_goron/punching_goron_yaze_4bpp.bin` | `128x32` (1p): `0x0000` Ready `(0,0)`, Windup `(32,0)`, Smash `(64,0)` `32x32` + Dust A/B `(96,0)/(112,0)` | Universal `LW SP4` | `0..15` |
| `wayward_wave1` | `Data/graphics/npcs/wayward_wave1_editable.png`<br>`Data/graphics/npcs/wayward_wave1_yaze_4bpp.bin` | `128x32` (1p): `0x0000` Slot 1 CHR `$40-$7F` — Milk Cart F0/F1 + Malon 4 poses (`16 x 16x16`) | Universal `LW SP4` (`wayward_wave1_yaze_palette.pal`) | `0..15` |
| `wayward_wave2` | `Data/graphics/npcs/wayward_wave2_editable.png`<br>`Data/graphics/npcs/wayward_wave2_yaze_4bpp.bin` | `128x32` (1p): `0x0000` Slot 1 Pack 1 CHR `$40-$7F` — Peddler `32x32`, Postman, Carpenter, Anju, Granny, Wise Elder (`16 x 16x16`) | Universal `LW SP4` (`wayward_wave2_yaze_palette.pal`) | `0..15` |
| `hylian_guard` | `Data/graphics/editable/hylian_guard/hylian_guard_editable.png`<br>`Data/graphics/editable/hylian_guard/hylian_guard_yaze_4bpp.bin` | `128x64` (2p): `0x0000` Tier 1 Emerald (`SP4`) + Tier 2 Cobalt (`SP2`) + Tier 3 Indigo (`SP5 C1..C7`) bodies; `0x0800` Shared Steel Helmets & Halberd (`SP1`) | `LW SP4` + `LW SP2` + `SP5 C1..C7` + `SP1` (`hylian_guard_sp1_palette.pal`) | `0..15` (`0..7` on Tier 3) |

### Expanded Linear 4BPP Catalog (`+50` Assets -> `61` Total Registered!)
In addition to the 11 custom-packed `block_map` / `custom_script` sheets above, `Data/graphics/yaze_editable_manifest.json` registers **50 linear 4BPP sheets** across 6 categories (`--list --category <cat>`):
- **`player` & `masks` (10 full 28 KB `14`-page sheets):** `mc_link_sheet`, `bunny_link`, `deku_link`, `zora_link`, `wolf_link`, `minish_link`, `garo_master`, `gbc_link`, `gbc_dark_link`, `moosh` (in-place `yaze_4bpp_bin == compiled_4bpp` + authentic Mask BGR555 `.pal` companions!).
- **`items` (15 sheets):** `deku_flower_wings`, `gust_jar_world`, `bombchu_world`, `vanilla_shields_lw`, `gbc_shields_dw`, `switch_hook_receipt`, `gbc_travel_bird`, `magic_bubble`, `fishing_rod_gfx`, `floater_gfx`, `magic_bean_gfx`, `morningstar_gfx`, `cane_gfx`, `hammer_gfx`, `block_gfx`.
- **`enemies` & `npcs` (3 sheets):** `ice_wolfos`, `farore_d8_low`, `farore_reach`.
- **`bosses` (12 sheets):** `dark_link`, `ganondorf`, `ganon_beast`, `ganondorf_floor`, `kydreeok`, `kydreeok_phase2`, `manhandla`, `twinrova`, `d8_boss_stage1..3`, `d8_boss_death`.
- **`packs` (10 GameyFireBro packs with live `.col` BGR555 palettes):** `gfb_eow_poe_lantern`, `gfb_pig_moblins`, `gfb_chain_chomp`, `gfb_gibdo`, `gfb_gibdo_front`, `gfb_cheep_blooper`, `gfb_cheep_anim`, `gfb_blooper_anim`, `gfb_red_octorok`, `gfb_red_octorok_modular`.

### Native 3BPP Source-Backed Sheets (`$D7` Impa, `$B3/$B6/$BA`, `$DF..$F9`)
Inspect or re-LZ2-pack any source-backed native 3BPP sheet without mutating base `rom`:
```bash
python3 Scripts/Generate/sync_yaze_editable_art.py --list-native
python3 Scripts/Generate/sync_yaze_editable_art.py --sync-native-override D7 --dry-run
```

Run `python3 Scripts/Generate/sync_yaze_editable_art.py --list` at any time to see every registered asset, its Scratch Pad offsets, and live sync status.

---

## Quick 2-Command Workflows

### Workflow A — Editing Directly in Yaze (Scratch Pad / 4BPP BIN)
1. Open **Yaze -> Graphics Editor -> Scratch Pad**, set **`SNES bpp = 4`**, pick the asset's `*_yaze_4bpp.bin` (and its `*_yaze_palette.pal`, or `*_sp1_palette.pal` on Page 1 `0x0800` for dual-palette `deku_baba` / `gbc_tingle`), enter the page byte offset from the table above, click **Import 64 tiles from BIN**, edit, and click **Export BIN**.
2. Repack the compiled ROM `.4bpp`, sync the sibling `*_editable.png`, and preview:
   ```bash
   python3 Scripts/Generate/sync_yaze_editable_art.py --import <id> --from-yaze-4bpp
   python3 Scripts/Generate/sync_yaze_editable_art.py --preview <id> /tmp/<id>_preview.png
   ```
   *(You can also pass an explicit file path: `--from-yaze-4bpp /path/to/edited.bin`.)*

### Workflow B — Editing Indexed PNG (Aseprite / Pixaki / GIMP / Yaze Image Import)
1. Open the asset's `*_editable.png` in your pixel editor. Paint inside active sprite boxes using only the asset's allowed palette indices (leave empty gutters transparent and keep the bottom 8 px swatch strip intact).
   - **Yaze Image Import tip:** You can also open `*_editable.png` in Yaze's **Image Import** panel and click **Save 4bpp .bin** directly over `*_yaze_4bpp.bin` — Yaze strips the 8 px palette row automatically and writes the exact bit-identical `128 x H` 4BPP sheet.
2. Repack the compiled ROM `.4bpp`, sync `*_yaze_4bpp.bin`, and preview:
   ```bash
   python3 Scripts/Generate/sync_yaze_editable_art.py --import <id> --from-png
   python3 Scripts/Generate/sync_yaze_editable_art.py --preview <id> /tmp/<id>_preview.png
   ```
   *(Individual `Scripts/Generate/build_*_art.py` scripts automatically honor edits saved to the canonical `*_editable.png` and stay green under `--check`; pass `--from-builtin` to compare against the original ASCII reference grids.)*

### Dual-Palette Sheets (`deku_baba`, `gbc_tingle`)
- Both dual-palette sheets isolate their second palette (`SP1`) onto **Page 1 (`0x0800`)**, while **Page 0 (`0x0000`)** holds the primary palette (`LW SP4` / `DW SP4`).
- In Yaze Scratch Pad, load `*_yaze_palette.pal` on Page 0 (`0x0000`) and `*_sp1_palette.pal` on Page 1 (`0x0800`) so every tile displays in authentic live colors with zero clashing.
- Run `--preview <id> /tmp/<id>_preview.png` to inspect all pages rendered simultaneously with each region's true live SNES palette.

---

## Adding New Custom 4BPP Art (e.g. `wayward_wave3`)

Any fixed-layout custom 4BPP sprite sheet plugs into the unified workflow with **one manifest entry** in `Data/graphics/yaze_editable_manifest.json`:
1. Add an entry with `"tile_layout": {"kind": "block_map", "sheet_width": 128, "sheet_height": 32 * pages, "compiled_bytes": ..., "blocks": [...]}` mapping each compiled `src_offset` tile block to its `(sheet_x, sheet_y, width, height)` on the `128 x H` sheet.
2. Run:
   ```bash
   python3 Scripts/Generate/sync_yaze_editable_art.py --export <new_id>
   python3 Scripts/Generate/sync_yaze_editable_art.py --check
   ```

## Verification

```bash
python3 Scripts/Generate/sync_yaze_editable_art.py --check
python3 -m unittest Tests.test_yaze_editable_art -v
```
