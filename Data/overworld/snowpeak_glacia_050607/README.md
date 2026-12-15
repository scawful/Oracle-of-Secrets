# Mount Snowpeak East & D5 Glacia Estate Approach (`$05 / $06 / $07`) Polish Plans

Story- and progression-grounded `"before"`-guarded native `z3ed overworld-set-tiles` plans for the 3-screen Act II **D5 Glacia Estate exterior approach** (`$05` Snow Mountain Central Pass → `$07` Snow Mountain East Peak → Abyss `$47` → `$07` NW Return Summit → `$06` D5 Glacia Estate Courtyard).

## Live ROM Baseline & Rehearsed Checksums
- **Live Editable ROM Baseline (`Oracle-of-Secrets.yazeproj/rom`):**
  - **SHA-256:** `2318e2a41efe5fefb0de7080a06c249ff46612365d3cbac8635525a8b20c924e`
  - **SHA-1:** `a102ffe8602c1cd4cb9cfae41363934bfbcd97a9`
- **Rehearsed Post-Apply Scratch ROM (`work_snowpeak_050607.sfc`):**
  - **SHA-256:** `27fc258ce94c9bd9b63525c6c0e055659f65618630d55bf3cf057da33ea18a93`
  - **SHA-1:** `113c0ce405b8281ff2a301146b011a1f718b1cf0`

## Scope (`289` Guarded Tiles Across 3 Screens — `0` New Tile16s, `0` Drawn Art, `0` Overlay Bleed)
All three screens use `overlay = 0x0095` (snowy-forest parallax chasm), so every placed tile is strictly verified 100% opaque on white snow (no color-0 subscreen bleed) and uses true rounded dirt corners (`0x09E/0x0A0/0x0AD/0x0A6`) with chamfered diagonals (`0x17C/0x0AC/0x688`) only on true 45° bends:

1. **`01_05_snowpeak_central_pass.json` (`84` tiles on `0x05`)** — Guides players smoothly from the `$04` South Bridge to **Old Man's Cave (`Ent 0x30`, `0xF3`)**, curves from **West Peak Tunnel (`Ent 0x31`)** onto the **Central Suspension Bridge (`Booki 0xCC`)**, and sweeps past **Tingle's Glacia Map Perch (`0x22`, `Msg 195`)** up to **East Peak Cave (`Ent 0x17`)**, anchored by an alpine waymarker & rock/mushroom clusters while keeping the **Thunder Ghost** arena and both hidden items `(5,10)` & `(21,21)` clear.
2. **`02_06_glacia_estate_approach.json` (`135` tiles on `0x06`)** —
   - Eliminates **`[WARN] CURV-002`** (`(2,9)` 17-tile flat vertical west wall) and **`[WARN] LANE-001`** (`(3,10)` 14-tile dead 1-wide west alley) by clearing the redundant outer double-rim (`x=2..15, y=8` & `x=2..3, y=9..20` → `0x8F3`) and stepping out cleanly at `y=21..22` (`0x7B8/0x31A` over `0x234/0x7B0`) into the lower terrace.
   - Replaces the shapeless lower-courtyard mud blob with an **East Glacia 4-Pillar Frost Altar (`(13..16, 23..26)`)** and a sculpted **West Overlook Promenade** curving from the South Stairfoot to a framed west balcony.
   - Connects the **High North Bridge** → **NE Cliff Stair** → **East Approach Switchback** → **Grand Estate Bridge** → frost-sparkle **Glacia Estate Forecourt** (**Koume & Kotake `0x2E` Courtyard Interception** & **D5 Glacia Estate `Ent 0x34`**), anchored by a southern east-ridge waymarker cairn.
3. **`03_07_snowpeak_east_peak.json` (`70` tiles on `0x07`)** —
   - Guides arrival from **`Ent 0x16`** onto the **South Bridge** with a framed SW/south overlook.
   - Eliminates **`[INFO] PROP-001`** (lonely rock `(28,25)`) and the stray floating pillar `(28,21)`, lays a sweeping **forked dirt plaza** connecting the South Bridge to BOTH **`Ent 0x56` Alpha Wolfos Cave (`Room $0120`)** and the **Grand East Stair** (leading to the NE Eon Abyss Warp Summit `(25,6)` → `$47` → NW Return Summit `(7,5)`) around **Koume & Kotake's Mountain Ambush (`0x2E`)**, anchored by a **Twin-Pillar Alpine Overlook Cairn** (`(26..28, 25..28)`).

**Protected 100% Untouched:** All outer borders (`x=0, x=31, y=0, y=31`), all `y=0..2` `0x8F3` sky/chasm backdrops, all 6 entrances/exits, both blue warp pads (`$07 (7,5) & (25,6)`), all 7 hidden items (`$05: (5,10)/(21,21)`, `$06: (9,19)/(12,19)`, `$07: (5,23)/(8,23)/(24,5)`), all bridges & stairs, Glacia Estate facade, all 17 p1+p2 sprite placements (`17/17 OK`), and all 189 other maps (`0px` foreign diff).

## Guarded Live-Write Sequence (Gated on Scawful Visual Approval)
Run from repo root with `/Users/scawful/.local/yaze/dev/current/z3ed` (`OOS_YAZE_CHANNEL=dev`):

```bash
set -euo pipefail
Z3ED=/Users/scawful/.local/yaze/dev/current/z3ed
LIVE=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom
MANIFEST=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/source-native/Roms/hack_manifest.json
EXPECTED_SHA=2318e2a41efe5fefb0de7080a06c249ff46612365d3cbac8635525a8b20c924e
PLAN_DIR=Data/overworld/snowpeak_glacia_050607

# 1. Preflight & SHA-256 pin
python3 Scripts/Agents/promote_live_rom.py preflight
ACTUAL_SHA=$(shasum -a 256 "$LIVE" | awk '{print $1}')
test "$ACTUAL_SHA" = "$EXPECTED_SHA" || { echo "SHA mismatch: $ACTUAL_SHA"; exit 1; }

# 2. Rollback snapshot
BACKUP="/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/backups/pre-snowpeak-050607-${ACTUAL_SHA:0:8}-$(date +%Y%m%d)"
mkdir -p "$BACKUP"
cp "$LIVE" "$BACKUP/rom"
cp "$(dirname "$LIVE")/project.yaze" "$BACKUP/project.yaze"
cp "$(dirname "$LIVE")/manifest.json" "$BACKUP/manifest.json"

# 3. Sequential read-only dry-run then guarded native write
for plan in \
  01_05_snowpeak_central_pass.json \
  02_06_glacia_estate_approach.json \
  03_07_snowpeak_east_peak.json; do
  "$Z3ED" overworld-set-tiles --rom "$LIVE" --manifest "$MANIFEST" \
    --changes "$PLAN_DIR/$plan" --check-placements --fail-on-placement-error --format json
  "$Z3ED" overworld-set-tiles --rom "$LIVE" --manifest "$MANIFEST" \
    --changes "$PLAN_DIR/$plan" --check-placements --fail-on-placement-error \
    --write --allow-project-rom --format json
done

# 4. Verify diff scope (ONLY 0x05, 0x06, 0x07 tile16; 0 foreign maps) & reconcile
"$Z3ED" overworld-map-diff --rom "$LIVE" --baseline "$BACKUP/rom" --all --format json
python3 Scripts/Agents/promote_live_rom.py reconcile --rebuild --apply
```
