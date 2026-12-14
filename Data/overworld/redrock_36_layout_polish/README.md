# Red Rock Desert / Mt. Goron (`$36/$37/$3E/$3F`) Pass 4 — Tight Zelda-Guided 2-Phase Progression Funnel & Power Glove Gates

Declarative `"before"`-guarded native `z3ed overworld-set-tiles` plans targeting current live editable ROM baseline:
- **Baseline SHA-256:** `17067644dcf4e239bf96db019dace6ec94a83ff5a511c6935a5db8bcac6c3b47` (`SHA-1: f4e7b135a58f88f18405c591fb16e8b628541088`)
- **Rehearsed post-apply SHA-256:** `72d2d91a15382d99d10f9379fb13a32aeb525b22ae7c996c161848d174ff86d0` (`SHA-1: 1cfe3718889311ac441b37d180be1e782b20b8d4`)
- **Tile16 / GFX Scope:** Uses **100% existing `$36` Mt. Crenel Tile16 IDs + verified native `0x020F` Power Glove Lv1 pale-jade liftable quartz rock** (`tt=0x52`, reveals clean walkable `0x0DCA` brown rock-imprint; `0` new Tile16s, `0` GFX/palette edits, `0px` foreign-map diff across all 188 other maps).

## Unified Goron Region 3-Phase Progression Loop (`$36/$37/$3E/$3F ↔ $B0/$B1/$B8/$B9`)
Directly addresses scawful's 2026-12-14 review (*"still feels a bit too open eended no ? the goron region"*), coordinated 1:1 with Special Overworld `$B0/$B1/$B8/$B9` (`agy/goron-special-ow-1214`):
- **Phase 1 (Pre-Power-Glove — Single Guided Spine from `$35` Bridge -> `$B8` Outpost Camp & Shrine of Power `0x09`):**
  1. `$35` bridge (`x=0..1, y=13..14`) -> **Trail Guide `(12,13)`** (+ visible **Great Fairy Fountain `$5E -> $0115`** healing vine `(19,7..11)` and preview of **Power Glove Gate #1 `0x020F` at `(24,15)`** sealing the North Bridge ladder).
  2. Redundant East D6 Ladder (`22..24, 23..27`) **SEALED** -> player funnels down the **SINGLE West D6 Ladder (`10..12, 25..29`)** past Leever `(6,21)`, Magic Pedestal `(8,33)` dais, & West Cave `$1B ($00ED)` directly into **D6 Goron Mines Quarry Yard (`$27 -> $0098`)** (**Foreman `(16,34)`** & **Amphitheater Elder `(13,39)`** explain D6 is sealed).
  3. Redundant East Flank (`19..27, 46..50`) **SEALED** (elevating **Garo-Rumor Scout `(26,44)`** onto a scenic river overlook) -> player descends the **SINGLE centered Village Ladder (`14..16, 45..49`)** into **Goron Storage `$5F ($010D)` Mining Camp** & **Young Goron `(14,52)`** (safely north of GroundBomb `(12,54)`), crosses the **South Bridge (`y=54..56`)**, and follows the **walled Tier-1 Coastal Canyon (`$3F y=51..56`)** past **Power Glove Gate #2 `0x020F` at `(44,51)`**, Vulture `(43,53)`, & Geldman `(52,53)` straight into **`$B8` Goron Outpost Camp (`col 63, y=52..55`) -> Shrine of Power (`0x09 -> $84 -> $74`, Power Glove `0x1B`)**!
- **Phase 2 (Post-Power-Glove — High-Road Mountain Loop & Fast Return to D6!):**
  - Returning west across `$B0` Mid Seam (`col 63, y=20..22`, gated inside `$B0` by `0x020F`) unlocks an S-curve mountain high-road (`+766` newly reachable tiles, cutting redundant parallel climbs from 9 down to 5 purposeful climbs):
    - **North High-Road:** **Curled Boulder Goron `(44,21)`** (inside his 3-boulder camouflage ring) -> **SINGLE Tier-3 Ladder (`40..42, 13..17`)** -> Boomerang Goriya `(46,9)` -> **North River Bridge** -> lift **`(24,15)` `0x020F` Power Glove rock** for an instant return to Great Fairy `$5E` & D6! (Plus Vulture `(57,9)` -> `$B0` North Seam `col 63, y=7..8`.)
    - **South High-Road:** **SINGLE Tier-2 East Lookout Ladder (`56..58, 22..26`)** -> Leever `(52,31)` -> **SINGLE Twin-Beacon Recessed Red-Cobble Climb Canyon (`48..49, 36..40`)** -> Boomerang Goriya `(57,42)` + **Clifftop Magic Pedestal `(45,44)`** dais -> lift **`(44,51)` `0x020F` Power Glove rock** to drop back onto the Coastal Highway!

## Scope (`1,650` Guarded Tile16 Cells Across 4 Modular Quadrant Plans — Pass 4)
1. `01_nw_36_entry_terraces.json` (`279` tiles) — Seals redundant East D6 Ladder (`21..27, 23..27`), adds **Power Glove Gate #1 `0x020F` at `(24,15)`** (flanked by `0x07FC` at `(23,15)/(25,15)`) at the foot of the Tier-3 North Bridge ladder, stepped 2-height central canyon ridge, Trail Guide `(12,13)` welcome clearing, and Great Fairy `$5E` vine spur.
2. `02_sw_3e_d6_forecourt_village.json` (`413` tiles) — Seals redundant East Flank (`19..27, 46..50`, putting Garo-Rumor Scout `(26,44)` atop the river overlook) so the centered **3×5 Village Ladder (`14..16, 45..49`)** is the sole Tier-2 -> Tier-1 descent; keeps D6 Quarry Yard (`15..17, 36..37` rail + aligned pillar/fences on `y=37`), Elder `(13,39)` Amphitheater, Pedestal `(8,33)` dais, Storage `$5F` Mining Camp, and safe north walkway separated from GroundBomb `(12,54)`.
3. `03_ne_37_upper_terraces.json` (`540` tiles) — Eliminates dead-end chute & redundant ladders (cuts to **SINGLE Tier-3 Ladder `40..42`** and **SINGLE Tier-2 East Lookout Ladder `56..58`** by closing the `49..53` gap into a stepped canyon ridge); keeps recessed Tier-3 highland bay & 3-boulder camouflage ring around **Curled Boulder Goron `(44,21)`**.
4. `04_se_3f_coastal_terraces.json` (`418` tiles) — Cuts Tier-2 SE climbs to **SINGLE Recessed Twin-Beacon Red-Cobble Climb Canyon (`48..49, 36..40`)**; walls off the entire Tier-1 Coastal Canyon north edge (`36..62, 42..50`, with **Power Glove Gate #2 `0x020F` at `(44,51)`** sealing Overlook Ladder `43..45`), funneling Phase 1 straight into `$B8` (`col 63, y=52..55`) while protecting GroundBomb `(38,48)` in a western gravel cove and crowning Clifftop Pedestal `(45,44)` on its own pebble dais.

**Protected & Untouched:** All outer borders/seams (`x=0, x=63, y=0..4, y=57..63`), N-S river + banks + North/South bridges (`x=28..35`), West `$35` bridge, all 4 entrances (`$5E, $1B, $27` + colonnade + Overlay `0x0036`, `$5F`), both exits (`$98, $ED`), and all 40 sprites across p1/p2.

## Verification Summary (Scratch ROM `72d2d91a15382d99...`)
- **Dual-Phase BFS Reachability Proof from `$35` bridge `(2,13)`:**
  - **Phase 1 (Pre-Power-Glove, `0x020F` solid):** `1,064` reachable tiles; **12/12** Phase 1 spine landmarks reachable (`$35` -> Trail Guide -> `$5E` Fairy -> `$1B` -> Pedestal `(8,33)` -> `$27` D6 + Foreman -> Elder -> Garo Overlook -> `$5F` Storage + Young Goron -> South Bridge -> GroundBomb cove -> **`$3F -> $B8` South Seam**); **5/5** Phase 2 high-road targets cleanly GATED (`North Bridge`, `$B0 North`, `Boulder Goron`, `$B0 Mid`, `Clifftop Pedestal`).
  - **Phase 2 (Post-Power-Glove, `0x020F` passable):** `1,830` reachable tiles (`+766` newly unlocked high-road tiles!); **17/17** landmarks + **20/20** sprite cells (`40/40` p1+p2) **100% PASS**!
- `z3ed overworld-map-diff --all`: `192` maps compared; **ONLY `0x36, 0x37, 0x3E, 0x3F`** (`tile16` only; `0px` foreign diff across 188 other maps).
- `z3ed overworld-doctor`: `invalid_map_count: 0`, `critical_count: 0`; `overworld-validate --include-tail --check-tile16`: **`192/192` valid**, `0` pointer/decomp failures.
- `Scripts/Overworld/check_ow_grammar.py --maps 36,37,3E,3F`: **`0 ERROR`**, `6 WARN` (identical to baseline).
- `Scripts/Overworld/check_placement_ground.py --maps 36,37,3E,3F`: **`40/40 OK, 0 ERROR, 0 WARN`**.
- `Scripts/Build/check_tile16_pins.py --check-exits`: **`0 DIFF`** vs baseline.

## Guarded Live-Write Sequence (Requires Scawful/Overseer Approval)
Run from repo root with `/Users/scawful/.local/yaze/dev/current/z3ed` (`OOS_YAZE_CHANNEL=dev`):

```bash
set -euo pipefail
Z3ED=/Users/scawful/.local/yaze/dev/current/z3ed
LIVE=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom
MANIFEST=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/source-native/Roms/hack_manifest.json
EXPECTED_SHA=17067644dcf4e239bf96db019dace6ec94a83ff5a511c6935a5db8bcac6c3b47
PLAN_DIR=Data/overworld/redrock_36_layout_polish

# 1. Preflight & SHA-256 pin
python3 Scripts/Agents/promote_live_rom.py preflight
ACTUAL_SHA=$(shasum -a 256 "$LIVE" | awk '{print $1}')
test "$ACTUAL_SHA" = "$EXPECTED_SHA" || { echo "SHA mismatch: $ACTUAL_SHA"; exit 1; }

# 2. Rollback snapshot
BACKUP="/tmp/live_pre_ow36_layout_p4_${ACTUAL_SHA:0:8}.sfc"
cp "$LIVE" "$BACKUP"

# 3. Sequential dry-run then guarded write (every cell is before-guarded)
for plan in \
  01_nw_36_entry_terraces.json \
  02_sw_3e_d6_forecourt_village.json \
  03_ne_37_upper_terraces.json \
  04_se_3f_coastal_terraces.json; do
  "$Z3ED" overworld-set-tiles --rom "$LIVE" --manifest "$MANIFEST" \
    --changes "$PLAN_DIR/$plan" --check-placements --fail-on-placement-error --format json
  "$Z3ED" overworld-set-tiles --rom "$LIVE" --manifest "$MANIFEST" \
    --changes "$PLAN_DIR/$plan" --check-placements --fail-on-placement-error \
    --write --allow-project-rom --format json
done

# 4. Verify diff scope (ONLY 0x36/0x37/0x3E/0x3F tile16; 0 foreign maps) & reconcile
"$Z3ED" overworld-map-diff --rom "$LIVE" --baseline "$BACKUP" --all --format json
python3 Scripts/Agents/promote_live_rom.py reconcile --rebuild --apply
```
