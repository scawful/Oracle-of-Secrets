# Eon Abyss Wisdom Swamp Windmill (`$63/$64/$6B/$6C`) Defect-Cleanup Plans (`J-03`)

Declarative `"before"`-guarded native `z3ed overworld-set-tiles` plans targeting live editable ROM baseline:
- **SHA-256:** `3b12f89364d8d63c1a054c2aa0d7be582608f8e5c6a37b7191884c5cb87d8c78`
- **SHA-1:** `1b1c3e6d65260d9298ec2782701b9f68c8c0db7c`
- **Rehearsed post-apply SHA-256:** `89e3819abb148ae42beb1a73e670fa3985e336ab0d8c0ecb62586f599fae79f5` (`SHA-1: 1f3a180af747cc34790b21286eabb9c4e62b344d`)

## Scope (`59` Mechanical/Defect Tiles Only — Zero Unapproved Decor or Landform Rewrites)
1. `01_shoreline_and_hedge_fixes.json` (10 tiles) — Repairs 6 broken canal/village shoreline tiles (`(34,17)`, `(32,20)`, `(16,23/25/26/28)`) and clears the stray dry-land `0xCFC`/`0x305` + orphan `0x41C` hedge stub left of West Hut (`(19..20,21..22)`).
2. `02_seam_6a_6b_fix.json` (28 tiles) — Eliminates all 5 `[ERROR] SEAM-001` (`walkable_into_solid`) tiles along `$6A <-> $6B` (`@10, @12, @14, @27, @29`) with a seamless wooded bank + blue-backed swamp trees and clean water `0x2C3` at `(0..1,61)` (matching `x=2..3`, zero cut-off half-tree).
3. `03_nw_road_join.json` (14 tiles) — Connects the dead-end NW road (`(25..28,14..17)`) smoothly south to the west bridge (2 tiles wide, proper inner corners/banks; zero bush reshuffles).
4. `04_e66_terrace_gutter_cleanup.json` (7 tiles) — Removes **both** orphan `0xE66` floating ledge-tufts (`(43,9) -> 0x307` on Windmill plateau and `(20,10) -> 0x172` beside the NW meadow boulder; `0` `0xE66` tiles remain across `$63/$64/$6B/$6C`), aligns the Windmill terrace symmetrically across `x=44..50` with fence posts at `43/51` (`(50..52,10)`), and trims the stray village south dirt gutter beside the brick terrace (`(32,27..28) -> 0x172`).

**Protected & Untouched:** `$6C` (0 changes), stepped `$6C` / L-shaped `$6B` islands, SE peninsula walk toward `$6D`, NE plateau / `$54<->$64` passage, Windmill Option 2 (`46..50,1..9`), Option A cliff-face falls (`56..57,12..15`), Village V1 roofs/longhouse, Eon Owl `(44,8)`, all 27 sprites, all entrances/exits, all 13 hidden items, and all Tile16 definitions (`0` foreign-map diffs across all 192 maps). Optional landform/decor ideas are split out separately for scawful to pick (`optional_decor_pick_sheet_2x.png`) and are NOT included in these plans.

## Guarded Live-Write Sequence (Requires Scawful/Overseer Approval)
Run from repo root with `/Users/scawful/.local/yaze/dev/current/z3ed` (`OOS_YAZE_CHANNEL=dev`):

```bash
set -euo pipefail
Z3ED=/Users/scawful/.local/yaze/dev/current/z3ed
LIVE=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom
MANIFEST=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/source-native/Roms/hack_manifest.json
EXPECTED_SHA=3b12f89364d8d63c1a054c2aa0d7be582608f8e5c6a37b7191884c5cb87d8c78
PLAN_DIR=Data/overworld/abyss_63_windmill_polish

# 1. Preflight & SHA-256 pin
python3 Scripts/Agents/promote_live_rom.py preflight
ACTUAL_SHA=$(shasum -a 256 "$LIVE" | awk '{print $1}')
test "$ACTUAL_SHA" = "$EXPECTED_SHA" || { echo "SHA mismatch: $ACTUAL_SHA"; exit 1; }

# 2. Rollback snapshot
BACKUP="/tmp/live_pre_j03_${ACTUAL_SHA:0:8}.sfc"
cp "$LIVE" "$BACKUP"

# 3. Sequential dry-run then guarded write (each plan has per-cell before guards)
for plan in \
  01_shoreline_and_hedge_fixes.json \
  02_seam_6a_6b_fix.json \
  03_nw_road_join.json \
  04_e66_terrace_gutter_cleanup.json; do
  "$Z3ED" overworld-set-tiles --rom "$LIVE" --manifest "$MANIFEST" \
    --changes "$PLAN_DIR/$plan" --check-placements --fail-on-placement-error --format json
  "$Z3ED" overworld-set-tiles --rom "$LIVE" --manifest "$MANIFEST" \
    --changes "$PLAN_DIR/$plan" --check-placements --fail-on-placement-error \
    --write --allow-project-rom --format json
done

# 4. Verify diff scope (ONLY 0x63, 0x64, 0x6B tile16; 0 foreign maps) & reconcile
"$Z3ED" overworld-map-diff --rom "$LIVE" --baseline "$BACKUP" --all --format json
python3 Scripts/Agents/promote_live_rom.py reconcile --rebuild --apply
```
