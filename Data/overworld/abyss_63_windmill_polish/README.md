# Eon Abyss Wisdom Swamp Windmill (`$63/$64/$6B/$6C`) Polish Plans (`J-03`)

Declarative `"before"`-guarded native `z3ed overworld-set-tiles` plans targeting live editable ROM baseline `3001f8e326a89ddac71ef023921ed62ae3d93d39c8f731cf43ec5888be5e9675`.

Apply in numbered order (`01` → `05`) using `/Users/scawful/.local/yaze/dev/current/z3ed` (`OOS_YAZE_CHANNEL=dev`), dry-running without `--write` first. Live promotion requires Justin's OK plus `promote_live_rom.py preflight` and `reconcile --rebuild --apply`.

## Included Plans (134 Tiles Total, 0 Foreign-Map Diffs, 0 New Tile16 Defs)
1. `01_shoreline_and_hedge_fixes.json` (10 tiles) — Fixes 6 broken canal/village shoreline tiles (`(34,17)`, `(32,20)`, `(16,23/25/26/28)`) and removes the stray dry-land `0xCFC` + orphan `0x41C` hedge left of West Hut.
2. `02_seam_6a_6b_fix.json` (28 tiles) — Eliminates all 5 `[ERROR] SEAM-001` (`walkable_into_solid`) tiles along `$6A <-> $6B` (`@10, @12, @14, @27, @29`) with seamless wooded bank + blue-backed swamp trees.
3. `03_swamp_islands_and_se_peninsula.json` (50 tiles) — Fixes the broken overlapping `$6C` center island and `$6B` L-island concave shoreline notch (preserving all hidden items & sprites), and dresses the blank SE peninsula (`x=59..62`) with framed GBC trees/flowers/bushes.
4. `04_nw_road_and_meadow_polish.json` (24 tiles) — Connects the dead-end NW road smoothly south to the west bridge and resolves all 6 `PROP-001` lonely bushes on `$63`.
5. `05_windmill_terrace_and_village_polish.json` (22 tiles) — Removes the floating `0xE66` ledge-tuft `(43,9)`, aligns the Windmill gravel terrace across `x=44..50` with fence framing and balanced NE plateau dead-tree/boulder props (preserving Windmill Option 2, Eon Owl `(44,8)`, Option A cliff-face falls, and `$54<->$64` north passage), cleans the village south courtyard edge, and resolves all 5 `PROP-001` lonely bushes on `$64`.
