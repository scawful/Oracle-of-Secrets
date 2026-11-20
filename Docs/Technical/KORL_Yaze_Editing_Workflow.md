# King of Red Lions (KORL) — Yaze-Editable Graphics Workflow

King of Red Lions uses a zero-overrun sparse 4BPP NMI uploader (`Masks/korl_mount.asm`, Bank `$60`, worst-case `<= 960 B` NMI DMA). Instead of hand-editing packed sparse tiles or Python ASCII grids, all 12 boat hulls and 12 Wind Waker sails live in a **1:1 Yaze-compatible `128 x 256` editable master layout** backed by both an indexed PNG and a raw SNES 4BPP `.bin` sheet.

## Files in `Data/graphics/mounts/`

| File | Format | Purpose |
|---|---|---|
| `korl_editable_sheet.png` | `128 x 264` indexed 16-color PNG (`128 x 256` art + `8 px` Yaze palette strip) | Canonical editable source for Aseprite, Pixaki, GIMP, Photoshop, or Yaze **Image Import** (`--from-png`). |
| `korl_yaze_4bpp.bin` | `16,384 B` (`0x4000` B) linear `128 x 256` SNES 4BPP (`8 x 2048 B` pages) | Direct Yaze **Graphics Editor -> Scratch Pad** / Sprite BIN editing target (`--from-yaze-4bpp`). |
| `korl_yaze_palette.pal` | `32 B` (`16 x uint16` BGR555 LE) | Full 16-color SP-3 palette companion for Yaze / YY-CHR / Mesen2 (`bytes[18:32]` == `korl_palette.bin`). |
| `korl_sparse.4bpp` | Generated sparse 4BPP dictionary | Packed Bank `$60` ROM asset (`incbin` in `Masks/all_masks.asm`). Do not hand-edit. |
| `korl_sparse_tables.asm` | Generated Asar table include | Frame dimensions, OAM piece offsets, and group DMA pointers. Do not hand-edit. |
| `korl_palette.bin` | `14 B` (`7 x uint16` BGR555 LE) | Live `SP-3[9..15]` colors loaded by `KORL_LoadPalette`. |

> Seated Minish Cap Link riders (`CHR $08`, `SP-7`) are decoded directly from `Data/graphics/link/mc_link_sheet.4bpp` so Green/Blue/Red Mail swaps match walking Link 1:1.

---

## Sheet Layout & Yaze Scratch Pad Offsets (`128 x 256` px)

Every sprite sits **fully assembled** (no split `16x16` hardware tiles) on clean 8 px tile boundaries:

| Band | Sheet `Y` | Yaze Scratch Pad BIN Offset (`SNES bpp = 4`, 64 tiles = `2048 B`) | Slots (`X` origin, `W x H`) |
|---|---|---|---|
| **Side Cruise Hulls** *(+ Docked Side)* | `0..31` | `0` (`0x0000`) | `side_cruise_a` `(0, 0)` `56x28`, `side_cruise_b` `(64, 0)` `56x28` |
| **Side Boost Hulls** | `32..63` | `2048` (`0x0800`) | `side_boost_a` `(0, 32)` `56x28`, `side_boost_b` `(64, 32)` `56x28` |
| **Down Hulls** *(+ Docked Down)* | `64..111` | `4096` (`0x1000`) top 32 px / `5120` (`0x1400`) bottom 32 px *(full head + bow wave unsplit!)* | `down_cruise_a` `(0, 64)`, `down_cruise_b` `(32, 64)`, `down_boost_a` `(64, 64)`, `down_boost_b` `(96, 64)` (`24x42` each) |
| **Up Hulls** *(+ Docked Up)* | `112..159` | `7168` (`0x1C00`) top 32 px *(full head + neck unsplit!)* / `8192` (`0x2000`) bottom 32 px | `up_cruise_a` `(0, 112)`, `up_cruise_b` `(32, 112)`, `up_boost_a` `(64, 112)`, `up_boost_b` `(96, 112)` (`24x42` each) |
| **Side Sails** | `160..191` | `10240` (`0x2800`) | `side_cruise_a` `(0, 160)`, `side_cruise_b` `(32, 160)`, `side_boost_a` `(64, 160)`, `side_boost_b` `(96, 160)` (`24x32` each) |
| **Down Sails** | `192..223` | `12288` (`0x3000`) | `down_cruise_a` `(0, 192)`, `down_cruise_b` `(32, 192)`, `down_boost_a` `(64, 192)`, `down_boost_b` `(96, 192)` (`24x32` each) |
| **Up Sails** | `224..255` | `14336` (`0x3800`) | `up_cruise_a` `(0, 224)`, `up_cruise_b` `(32, 224)`, `up_boost_a` `(64, 224)`, `up_boost_b` `(96, 224)` (`24x32` each) |
| *(PNG only)* **Palette Strip** | `256..263` | *(Auto-stripped by Yaze Image Import & `build_korl_art.py`)* | `16 x (8x8)` swatches for color indices `0..15` |

### Palette (`SP-3[9..15]`)

KORL uses **only** index `0` (transparent) and indices `9..15` (so vanilla `SP-3[1..8]` stays untouched):

| Index | Default RGB | Role |
|---|---|---|
| `0` | Transparent (`tRNS=0`) | Ocean backdrop / transparent pixel |
| `1..8` | *(Unused — keep empty)* | Reserved for vanilla `SP-3[1..8]` |
| `9` | `#401818` | Deep mahogany-crimson outline |
| `10` | `#982820` | Dark crimson hull shade / inner cockpit deck |
| `11` | `#E03820` | Vivid King of Red Lions crimson hull |
| `12` | `#F0C030` | Warm gold horns, rudder, nose, sail boom |
| `13` | `#F8F8F0` | Warm ivory-white gunwale, beard, sail canvas, bow foam |
| `14` | `#B0B8C0` | Cool silver-gray sail shade & wake mist |
| `15` | `#30A070` (`$3A86`) | Wind Waker emerald-teal mast & spiral crest *(sentinel; must not equal `$14A5`, `$239F`, or `$0240`)* |

---

## Workflow A — Editing Directly in Yaze (Scratch Pad / 4BPP BIN)

1. Open **Yaze -> Graphics Editor -> Scratch Pad** (or bind `Data/graphics/mounts/korl_yaze_4bpp.bin` as a `4bpp` BIN graphics source in Sprite Editor and open in Scratch).
2. Set **`SNES bpp = 4`**, pick `Data/graphics/mounts/korl_yaze_4bpp.bin`, and enter the **BIN byte offset** for the band you want to edit from the table above (for example, `0` for Side Cruise Hulls or `5120` for the Down dragon head).
3. Click **Import 64 tiles from BIN**, edit pixels using color IDs **`0`** (transparent) and **`9..15`**, then click **Export BIN** to write the 2048-byte chunk back in-place.
4. Repack the ROM sparse tiles, sync `korl_editable_sheet.png`, and render a live ocean preview in one command:
   ```bash
   python3 Scripts/Generate/build_korl_art.py \
     --from-yaze-4bpp Data/graphics/mounts/korl_yaze_4bpp.bin \
     --preview /tmp/korl_preview.png
   ```

> **Tip (Yaze Image Import -> Save 4bpp .bin):** You can also open or paste `Data/graphics/mounts/korl_editable_sheet.png` in Yaze's **Image Import** panel (indexed PNG or RGB PNG with the bottom 8 px swatch strip intact) and click **Save 4bpp .bin** directly over `Data/graphics/mounts/korl_yaze_4bpp.bin` — Yaze strips the 8 px swatch row automatically and outputs the exact `16,384 B` format.

---

## Workflow B — Editing the Indexed PNG (Aseprite / Pixaki / GIMP / Photoshop)

1. Open `Data/graphics/mounts/korl_editable_sheet.png` in any pixel editor. Because it is an indexed 16-color PNG with exact `SP-3[9..15]` colors (and an 8 px bottom swatch strip), live Wind Waker colors display immediately.
2. Paint pixels inside the sprite boxes using only indices `0` and `9..15` (leave the 8 px margins between boxes transparent and keep the bottom 8 px palette strip intact).
   - To tweak colors as well, edit palette entries `9..15` (and matching bottom swatches if saving as RGB); `build_korl_art.py` quantizes them cleanly to SNES BGR555 and updates `korl_palette.bin` + `korl_yaze_palette.pal`.
3. Repack the ROM sparse tiles, sync `korl_yaze_4bpp.bin` + `korl_yaze_palette.pal`, and render a live ocean + MC Link preview:
   ```bash
   python3 Scripts/Generate/build_korl_art.py \
     --from-png Data/graphics/mounts/korl_editable_sheet.png \
     --preview /tmp/korl_preview.png
   ```
   *(Since `korl_editable_sheet.png` is the canonical source, running `python3 Scripts/Generate/build_korl_art.py` with no flags also repacks from it directly.)*

---

## Hardware Constraints Checked Automatically

`build_korl_art.py` fails fast with exact pixel coordinates if an edit violates SNES hardware budgets:
- **Palette purity:** Only indices `0` and `9..15` may appear inside sprite boxes; margins/gutters outside the 24 boxes must remain `0`.
- **4 x `16x16` hull coverage (`512 B` VRAM & `512 B` docked WRAM backup):**
  - Side (`56x28`): `(0..15, 12..27)`, `(16..31, 12..27)`, `(32..47, 12..27)`, `(40..55, 0..15)`.
  - Down (`24x42`): `(4..19, 0..15)`, `(0..15, 16..31)`, `(8..23, 16..31)`, `(4..19, 26..41)`.
  - Up (`24x42`): `(4..19, 0..15)`, `(0..15, 13..28)`, `(8..23, 13..28)`, `(4..19, 26..41)`.
- **Narrow `8x16` sail wing band (`320 B` total sail VRAM):**
  - Side / Down sails (`24x32`): columns `16..23` must keep non-zero pixels inside rows `y = 7..22`.
  - Up sails (`24x32`): columns `0..7` must keep non-zero pixels inside rows `y = 7..22`.
- **VBlank DMA & Bank `$60` budget:** Worst-case NMI DMA across all `12 x 12` frame transitions must remain `<= 960 B`, and the sparse dictionary must stay `<= 12,288 B` under `$60C000`.

## Verification

After any graphic edit, run:
```bash
python3 Scripts/Generate/build_korl_art.py --check
python3 -m unittest Tests.test_korl_mount -v
```
To re-export editable sheets from the current canonical PNG source (or reset to the built-in V3.13 reference grids with `--from-builtin`):
```bash
python3 Scripts/Generate/build_korl_art.py --export-editable
```
