# Lupo Mountain (`$4D` + `$55`) Overhaul Plans

Authoring branch: `agy/lupo-mountain-1214` (base `master` `90104dda7`).
Pinned live ROM baseline verified by read-only dry-runs:
`08668d7947612d5e8b4232bc5841a5ad651bbcb78feae176379d9f76391f3e74` (`~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom`).

## Scope & Reserved Space Protection
- **Edited screens:** ONLY **`$4D`** (Lupo Summit — Kydreeok Dragon Boss Pit `0x7B -> Rm $0002`, Cliff Cave `0x36 -> Rm $0010`, Upper Ridge Power Glove Vault) and **`$55`** (Lupo Ascent — Singing Eon Goron `(4,14)` + Twin Volcanic Ladder Towers).
- **Zero overlap with reserved Fortress of Secrets space:** Per AFS `scawful-fortress-space-reserved.md` and `dw-42-is-pyramid-not-lupo.md`, **`$4B/$4C/$53/$54`** are reserved scawful WIP space and have **0 tiles / 0 pixels modified**.
- **Palette & kit purity:** 100% native `dw-lupo-fortress` Tile16 IDs (`0x0190` warm flagstone, `0x0328..0x0331` slate-blue volcanic pines, `0x06A0` stone pillars, `0x0624..0x0628` stepped cliff corners, `0x0036` volcanic shrub). **0 new Tile16s**, **0 Tile16 definition edits**, **0 drawn art**, **0 outer screen border edits** (`x=0`, `x=31`, `$55 y=31`, `$4D y=0` untouched).

## Design Improvements (Addressing Justin's "kind of boring" Feedback)
1. **Kydreeok Dragon Boss Sanctum (`$4D`, Pit `0x7B` at `(17..18, 25..26) -> Rm $0002`):** Framed the boss pit in a symmetric 6×6 ancient stone flagstone ritual sanctum (`0x0190` at `(15..20, 23..28)`) anchored by 4 corner obelisks (`0x06A0`) and connected to Cliff Cave `0x36` (`(14,15) -> Rm $0010`) via a 2-wide flagstone causeway with symmetric gateposts.
2. **Unblocked Left 3-Tier Ladder Tower & Centered 4-Wide Royal Avenue (`$55 <-> $4D`):** Cleared the dead-end stump wall and fence (`(18, 0..5)`) at the top of `$55`'s dramatic 3-tier ladder climb, replacing them with a dead-centered 4-wide (`x=16..19`) flagstone Royal Avenue flanked by mirrored 2×2 slate-pine groves (`x=11..14` West, `x=20..23` East) that crosses `$55 y=0 <-> $4D y=31` 1:1 straight into Kydreeok's Sanctum.
3. **Repaired Power Glove Treasure Vault (`$4D` Upper Ridge):** Sealed the 2-tile bypass at `(12..13, 2..3)` with a slate pine so the existing `0x020F` Power Glove boulders at `(21..22, 7)` (now framed by `0x06A0` gate pillars and flagstone approach pads) genuinely gate **Collectible `(27,5)`** resting on a 3×3 ancient stone shrine dais (`(26..28, 4..6)`), while removing the 25-tile prison fence stubs.
4. **Singing Eon Goron Ceremonial Hearth (`$55` `(4,14)`):** Built a 3×3 flagstone singing hearth (`(3..5, 13..15)`) with twin stone bollards (`(2,14)/(6,14)`) and paired purple shrubs for the Singing Eon Goron (`Sprites/NPCs/goron.asm:123`).
5. **Palette Harmony & Grammar Fixes:** Replaced jarring olive-yellow-cornered stumps (`320/321/31B/31C`) and rocks (`506`) across both arenas/towers/foothills with slate-blue volcanic pines (`328..331`, zero yellow bleed), stepped the flat 18-tile `$55 y=28` cliff wall at `(12..16, 27..28)` (`CURV-002` fixed), and grouped all lonely bushes into pairs (`PROP-001` fixed).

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

## Verification Summary (Rehearsed Scratch Cart `3d041a37e207...`)
- **Plans:** `01` (`205` tiles on `$4D`) + `02` (`219` tiles on `$55`) = **`424` tiles** (`0` problems, `0` placement errors, `0` bytes outside save ranges, `readback_mismatches: 0`).
- **`overworld-map-diff --all`:** `192` maps compared; ONLY `['0x4D', '0x55']` (`tile16` only); `0` foreign diffs across 190 other maps.
- **Neighbor pixel-exact check:** `0px` diff on `$4B`, `$4C`, `$53`, `$54`, `$56`, `$5D`.
- **`overworld-doctor`:** `has_problems: False`.
- **`overworld-validate --include-tail --check-tile16`:** `192/192` valid, `0` invalid, `0` pointer/decompress failures.
- **`check_overworld_seams.py --region abyss`:** `80` seams checked, `0` error seams (`0` error tiles).
- **`check_ow_grammar.py --maps 4D,55`:** `CURV-002` (`0`), `PROP-001` (`0`), `0` new errors/warnings.
- **`check_placement_ground.py --maps 4D,55`:** `4/4 OK, 0 ERROR, 0 WARN`.
- **Dual-phase `overworld-walk`:**
  - `$4D` Pre-Glove (`00,22,48,64`): seals Collectible `(27,5)` in isolated Vault component (`256` cells, `edges=[]`) while keeping Octorok `(16,8)`, Cave `0x36`, Kydreeok Pit `0x7B`, and all 3 south passes open.
  - `$4D` Post-Glove (`+52`): merges Vault (`556 + 256 + 8 = 820` cells), unlocking Collectible `(27,5)`.
  - `$4D S` <-> `$55 N` edge runs: 100% 1:1 identical `[[4,13], [30,39], [48,57]]` (three 10-tile8-wide passes including the new centered Royal Avenue).
