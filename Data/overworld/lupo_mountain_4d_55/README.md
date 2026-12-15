# Lupo Mountain (`$4D` + `$55`) Overhaul Plans (Pass 2 — Natural Alpine Variety)

Authoring branch: `agy/lupo-mountain-1214` (base `master` `90104dda7`).
Pinned live ROM baseline verified by read-only dry-runs:
`2318e2a41efe5fefb0de7080a06c249ff46612365d3cbac8635525a8b20c924e` (`~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom`).

## Scope & Reserved Space Protection
- **Edited screens:** ONLY **`$4D`** (Lupo Summit — Kydreeok Dragon Boss Pit `0x7B -> Rm $0002`, Cliff Cave `0x36 -> Rm $0010`, Upper Ridge Power Glove Vault) and **`$55`** (Lupo Ascent — Singing Eon Goron `(4,14)` + Twin Volcanic Ladder Towers).
- **Zero overlap with reserved Fortress of Secrets space:** Per AFS `scawful-fortress-space-reserved.md` and `dw-42-is-pyramid-not-lupo.md`, **`$4B/$4C/$53/$54`** are reserved scawful WIP space and have **0 tiles / 0 pixels modified**.
- **Palette & kit purity:** 100% native existing ROM Tile16 IDs verified palette-clean in `$4D/$55` (`0x0190` focal Sanctum rim, `0x09E..0x0C6` framed smooth-slate terraces, `0x0AE5` warm packed mountain dirt, `0x0034` slate-cobble ladder pads, `0x021B` volcanic boulders, `0x0328..0x0331` slate alpine pines, `0x06A0` pillars, `0x0624..0x0628` stepped cliff corners, `0x0036` purple volcanic shrubs). **0 new Tile16s**, **0 Tile16 definition edits**, **0 drawn art**, **0 outer screen border edits**.

## Pass 2 Redesign (Addressing Justin's *"too much reuse of that tile type"* Feedback)
1. **Slashed golden waffle (`0x0190`) by ~90% (`115` -> ONLY `12` tiles total across BOTH screens):**
   - Reserved **exclusively** as a tight 12-tile sacred stone rim hugging **Kydreeok Boss Pit `0x7B`** (`(16..19, 24..27)` minus the 2×2 pit), anchored by 4 carved pillars (`0x06A0`), and **`0` tiles of `0x0190` on `$55`**.
2. **Slashed identical dome-tree (`0x0328..0x0331`) spam (`~36` -> `8` per screen):**
   - Replaced monotonous dome-tree rows and stuffed tower gorges with **compact 2–3 boulder volcanic rockfalls (`0x021B`, zero yellow bleed)**, open rocky mountain vistas, paired alpine shrubs (`0x0036`), and sparse landmark pines.
3. **Distinct Natural Alpine Surfaces & Architectural Landmarks:**
   - **Framed Smooth-Slate Terraces (`0x09E/09F/0A0 / 0A9/0C6/179 / 0AD/0A5/0A6`):** Carved brown-rimmed stone stages for **Singing Eon Goron's Amphitheater (`$55 (3..5, 13..15)`)** and **Collectible `(27,5)`'s Treasure Altar (`$4D (26..28, 4..6)`)** inside the repaired Power Glove Vault.
   - **Warm Packed-Dirt Mountain Footpaths (`0x0AE5`) + 2-Tile Slate-Cobble Ladder Landings (`0x0034`):** Replaces the sprawling waffle highway with a natural alpine dirt trail leading from the **unblocked Left 3-Tier Tower** & Right 2-Tier Tower across the 1:1 matched `$55 <-> $4D` seam straight into Kydreeok's Sanctum and Cliff Cave `0x36`.
4. **All Mechanical & Grammar Wins Preserved:**
   - Power Glove Vault (`0x020F` boulders at `(21..22, 7)`) sealed against bypass & verified Pre/Post-Glove.
   - Left 3-Tier Tower dead-end fence/stump wall cleared into `$4D` Central Pass.
   - Flat 18-tile `$55 y=28` cliff wall stepped at `(12..16, 27..28)` (`CURV-002` fixed); all lonely bushes paired (`PROP-001` fixed).

## Guarded Native `z3ed` Apply Commands (for Approved Live Promotion)

Every change carries an explicit `"before"` Tile16 guard. Run dry-runs first, then `--write --allow-project-rom` only after coordinator/Justin promotion approval:

```bash
LIVE="/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"

# 1. Read-only dry-runs (verify 0 problems, 0 placement errors)
z3ed overworld-set-tiles --rom "$LIVE" \
  --changes Data/overworld/lupo_mountain_4d_55/01_4d_kydreeok_sanctum_and_vault.json \
  --check-placements --fail-on-placement-error --summary-only

z3ed overworld-set-tiles --rom "$LIVE" \
  --changes Data/overworld/lupo_mountain_4d_55/02_55_lupo_ascent_and_singing_goron.json \
  --check-placements --fail-on-placement-error --summary-only

# 2. Apply (only when approved for live promotion)
z3ed overworld-set-tiles --rom "$LIVE" \
  --changes Data/overworld/lupo_mountain_4d_55/01_4d_kydreeok_sanctum_and_vault.json \
  --check-placements --fail-on-placement-error --summary-only --write --allow-project-rom

z3ed overworld-set-tiles --rom "$LIVE" \
  --changes Data/overworld/lupo_mountain_4d_55/02_55_lupo_ascent_and_singing_goron.json \
  --check-placements --fail-on-placement-error --summary-only --write --allow-project-rom
```

## Verification Summary (Rehearsed Scratch Cart `0e4e3f561d47...`)
- **Plans:** `01` (`183` tiles on `$4D`) + `02` (`220` tiles on `$55`) = **`403` tiles** (`0` problems, `0` placement errors, `0` bytes outside save ranges, `readback_mismatches: 0`).
- **`overworld-map-diff --all`:** `192` maps compared; ONLY `['0x4D', '0x55']` (`tile16` only); `0` foreign diffs across 190 other maps.
- **Neighbor pixel-exact check:** `0px` diff on `$4B`, `$4C`, `$53`, `$54`, `$56`, `$5D`.
- **`overworld-doctor`:** `has_problems: False`.
- **`overworld-validate --include-tail --check-tile16`:** `192/192` valid, `0` invalid, `0` pointer/decompress failures.
- **`check_overworld_seams.py --region abyss`:** `80` seams checked, `0` error seams (`0` error tiles).
- **`check_ow_grammar.py --maps 4D,55`:** `LANE-002` (`0`), `CURV-002` (`0`), `PROP-001` (`0`), `0` new errors/warnings.
- **`check_placement_ground.py --maps 4D,55`:** `4/4 OK, 0 ERROR, 0 WARN`.
- **Dual-phase `overworld-walk`:**
  - `$4D` Pre-Glove (`00,22,48,64`): seals Collectible `(27,5)` in isolated Vault component (`308` cells, `edges=[]`).
  - `$4D` Post-Glove (`+52`): merges Vault (`592 + 308 + 8 = 908` cells), unlocking Collectible `(27,5)`.
  - `$4D S` <-> `$55 N` edge runs: 100% 1:1 identical `[[4,13], [30,39], [48,57]]`.
