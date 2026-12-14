# Special Overworld Goron Coast / Volcanic Caldera (`$B0/$B1/$B8/$B9`) Pass 1 — Story- & Progression-Grounded Overhaul

Declarative `"before"`-guarded native `z3ed overworld-set-tiles` plans targeting live editable ROM baseline:
- **Baseline Live ROM SHA-256:** `615d94b68b469a88077eb9bb3497357a4e5331a57b246f802d94372e44b72cd2` (`SHA-1: 0fc603e060434f057eeeab71b40291862ff3962d`)
- **Rehearsed Post-Apply Scratch ROM SHA-256:** `13f579041bdf807de0496ddf47e4301770af72f4eb7da18904c11ad3e4190f54` (`SHA-1: e1486a7c7b983c9aedca9537d594007122c232f2`)
- **Special Overworld (`$80–$BF`) Goron Inventory:**
  - **`$B0/$B1/$B8/$B9` (Large 64×64, parent `0xB0`, `sw-set-b0-b1-b8`)** — Goron Volcanic Coast / Mt. Crenel Caldera / Shrine of Power Exterior / Darmani Spirit Altar / Goron Outpost Camp. **Edited here (`296` guarded cells across 4 modular plans).**
  - **`$B2/$BA` (Tall 32×64, parent `0xB2`, `sw-set-b2-ba`)** — Biggoron Summit (`$B2`) & Garo Outpost (`$BA`). Custom Biggoron art + held sprite placements (`decisions.org:36–67, 2990, 3060`); **kept untouched (`0px` diff)** with both east seams (`$B1 -> $B2` and `$B9 -> $BA`) preserved and framed.
  - All other `$80–$BF` maps are non-Goron (`$80/$82/$89/$8A` Korok Cove, `$83/$8B` Sea Garrison, `$84–$8F/$94` Sky Islands, `$A0/$A1` Fishing Village, `$A3/$A6/$A7/$AC/$AE/$AF` Courage Jungle, `$A8/$A9` Deku Village, `$AD/$B5` Ghost Ship Isles, Lyra Sea).
- **Tile16 / GFX Scope:** `0` new Tile16s, `0` GFX/palette edits, `0` Python ROM writers, `0` live ROM writes. Uses existing `$B0` tiles plus 100%-shared-sheet Mt. Crenel props verified in `$B0`'s live palette (`0xBE1/0xBE2/0x783/0xBE0` carved monolith pillars, `0xEC2/0xEC3/0xEC4` walkable sanctuary steps, and `0x0FF2` `WolfDig_CustomTile16`).

## Story & Player Journey Grounding (`decisions.org`, `Sprites/NPCs/goron_villager_cast.asm`, `Masks/wolf_mask.asm`, `expanded_messages.json`)
1. **Beat 1–2 (`$3F -> $B8` Goron Outpost Camp):** Player enters via the wide Epona/Spiked-Roll coast road (`$3F -> $B8 (0, 52..55)`) into the Goron Outpost Camp (`(11,44)` Camp Elder `$02BA`, `(14,49)` Sparring Trainer `$02BE/$02BF`, `(6,49)` Young Goron `$02BB`), who direct Link north past the lava ridge to the Shrine of Power.
2. **Beat 3–4 (`$B0` Shrine of Power Ceremonial Forecourt & Caves):** Mid-west canyon trail (`$37 -> $B0`) passes Cave `0x0B -> $83` (`(7,17)`) & Shrine Trail Overlook Scout (`(10,20)` `$01B2`), sweeping cleanly into the Shrine of Power Main Portal `0x09 -> $84` (`(21,21)`, Power Glove) and up to the twin north ridge caves `0x05 -> $86` (`(29,4)`) & `0x03 -> $76` (`(32,4)`).
3. **Beat 5 (`$B1` NE Darmani Twin-Pillar Spirit Altar — Required Goron Mask):** Cliff Scout (`(44,21)` `$02C0`: *"Old stairs climb the northeast mesa"*) directs Link up the approved stairs `(48..50, 14..18)` to **Darmani's unseen spirit** (`(48,12)` `$02C1`, Lens of Truth 44px reveal + Song of Healing 56px cast -> `GoronMaskOwned = $7EF466`), now framed by the canonical **Twin-Pillar Memorial Altar (`decisions.org:2205`)** with walkable stone steps (`0xEC2/0xEC3/0xEC4`) and symmetric 3-tile monolith pillars (`(47, 7..9)` & `(52, 7..9)`).
4. **Beat 6 (`$B9 (50, 55)` Real ASM Wolf Mask Dig Cache):** Unburies `!WolfDig_CalderaShore` (`Masks/wolf_mask.asm` L40, `100 Rupees`), previously buried under solid cliff corner `0x09D7`, by stepping the raised lava cliff 2 tiles west (`x=50 -> x=48`) with a pixel-exact lava corner stack (`0xF86/0xF84/0xECC -> 0xF81`), and stamps `0x0FF2` (`WolfDig_CustomTile16`) cleanly in a sheltered 2×2 volcanic shore alcove. *(Honest ASM note: `!WolfDig_CalderaRidge` at `(9, 1)` sits inside the sealed north border cliff wall `y=0..4` bordering `$A8/$A9` Deku Village; keeping the north border closed leaves `(9, 1)` as a separate ASM coordinate follow-up in `Masks/wolf_mask.asm`.)*
5. **Beat 7–8 (`$B1 -> $B2` Biggoron Summit & `$B9 -> $BA` Garo Outpost):** Frames both eastern crossings cleanly with stone sentinel pillars while preserving wide unobstructed lanes for Goron Spiked Roll (`$B9 -> $BA` gate at `$B2 (8,49)`).

## Modular Plans (`296` Guarded Tile16 Edits)
1. `01_b0_nw_shrine_approach.json` (`41` edits) — Caps sheared north cliff end `(14, 2..4)` (`0x9D7/0xD05/0x6FC`), smooths NW & mid-west canyon trails with matched dark-road pebbles, straightens the central lava river east bank `(27..30, 24..27)` eliminating the protruding cliff bump, and frames the Shrine of Power (`0x09`) forecourt with symmetric carved monolith pillars `(19, 23..24)` & `(24, 23..24)` and a 4-tile-wide pilgrim road.
2. `02_b1_ne_darmani_altar_and_bridges.json` (`75` edits) — Builds Darmani's Twin-Pillar Spirit Altar (`(47..52, 5..13)`, 3-tile monoliths + walkable stone sanctuary steps + entrance plinths; Darmani `(48,12)` and collectible `(49,7)` 100% unobstructed), smooths Twin Caves plateau borders, removes floating peak `(49, 24)` at the East Lava Bridge abutment, and frames the `$B1 -> $B2` Biggoron Summit crossing (`(60..62, 22..27)`).
3. `03_b8_sw_goron_outpost_camp.json` (`89` edits) — Collapses the hollow unreachable western cliff tube `(1..4, 34..50)` (eliminating Component 2's `90` unreachable cells while keeping `x=0` 100% untouched for `$3F` seam compatibility!) into a solid stepped mountain buttress joining the 5-high Outpost north cliff, widens the Epona/Spiked-Roll coast road through the Goron Outpost Camp, and adds grounded camp beacons `(3, 46..47)` & `(16, 47..48)`.
4. `04_b9_se_caldera_wolf_dig_and_garo_pass.json` (`91` edits) — Replaces the jagged SE lava stub `(49..50, 38..39)` with a clean 1-tile stepped south lava shore (`0` `CURV-002` warnings), removes both crab-pincer cliff arms `(41..42, 42..44)` & `(47..48, 42..44)` above Stair #9, unburies & activates real ASM Wolf Dig cache `0x0FF2` at `(50, 55)` with pixel-exact lava corners `(48, 59..61)`, smooths the SE Caldera Trail past Curled Boulder Goron `(38, 47)`, and frames the `$B9 -> $BA` Garo Outpost pass.

## Protected & Untouched
- **All 9 approved `$B0` mountain stair assemblies** (`preview-v1.json` `physical_page_display_words`): `(32,10)`, `(41,10)`, `(4,13)`, `(48,14)`, `(8,36)`, `(14,36)`, `(34,36)`, `(60,42)`, `(44,45)` — **0 tiles touched**.
- **All outer borders & seams** (`x=0`, `x=63`, `y=0..1`, `y=62..63`): 100% compatible with current live `$37/$3F`, `@sky-towers-owner`'s `redrock_36_layout_polish`, `$A8/$A9` Deku Village, and `$B2/$BA` Biggoron / Garo Outpost.
- **All 4 Shrine of Power entrances/exits** (`0x09/$84`, `0x0B/$83`, `0x05/$86`, `0x03/$76`), **all 3 lava bridges**, **all 21 sprites (`p1` + `p2` = `42` placements)**, and **all 188 foreign maps (`0px` diff)**.

## Verification Summary (Scratch ROM `13f579041bdf807d...`)
- **Live ROM read-only dry-run (`615d94b6...`):** All 4 plans `problem_count: 0`, `placement_audit: 42/42 OK, 0 errors`; live ROM SHA-256 unchanged.
- `z3ed overworld-map-diff --all`: `192` maps compared; **ONLY `0xB0, 0xB1, 0xB8, 0xB9`** (`tile16` only; `0` foreign maps).
- `z3ed overworld-validate --include-tail --check-tile16`: **`192/192` Valid, `0` Invalid**, `0` pointer/decompression failures.
- `z3ed overworld-doctor`: **`0` Critical, `0` Errors, `0` Warnings**.
- `Scripts/Overworld/check_ow_grammar.py --maps B0,B1,B8,B9`: **`0 ERROR, 9 WARN`** (identical to live baseline; `0` new warnings).
- `Scripts/Overworld/check_placement_ground.py --maps B0,B1,B8,B9`: **`42/42 OK, 0 ERROR, 0 WARN`**.
- `Scripts/Build/check_overworld_seams.py --maps 37,3F,A8,A9,B0,B1,B8,B9,B2,BA`: **`0 error seams (0 tiles)`**.
- `z3ed overworld-walk --map=0xB0 --body=link`: **1 single connected walkable component (`7445` cells; eliminated Component 2's 90 trapped hollow cells!)** connecting all 4 entrances, all 7 Goron NPCs, all 5 collectibles, all 3 West `$37/$3F` crossings, both East `$B2/$BA` crossings, and **`wolf_dig_se_0xFF2 (50, 55)`**.
- **Scope honesty:** Static, native `z3ed`, and `2×/3×` rendered proofs only; earned blank-SRAM Mesen2 playtest remains pending the sole operator (`f199f4ab`).

## Guarded Live-Write Sequence (Requires Scawful/Lead Approval)
Run from repo root with `/Users/scawful/.local/yaze/dev/current/z3ed` (`OOS_YAZE_CHANNEL=dev`):

```bash
set -euo pipefail
Z3ED=/Users/scawful/.local/yaze/dev/current/z3ed
LIVE=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom
EXPECTED_SHA=615d94b68b469a88077eb9bb3497357a4e5331a57b246f802d94372e44b72cd2
PLAN_DIR=Data/overworld/goron_special_ow_polish

# 1. Preflight & SHA-256 pin
python3 Scripts/Agents/promote_live_rom.py preflight
ACTUAL_SHA=$(shasum -a 256 "$LIVE" | awk '{print $1}')
test "$ACTUAL_SHA" = "$EXPECTED_SHA" || { echo "SHA mismatch: $ACTUAL_SHA"; exit 1; }

# 2. Rollback snapshot
BACKUP="/tmp/live_pre_goron_special_ow_p1_${ACTUAL_SHA:0:8}.sfc"
cp "$LIVE" "$BACKUP"

# 3. Sequential dry-run then guarded write (every cell is before-guarded)
for plan in \
  01_b0_nw_shrine_approach.json \
  02_b1_ne_darmani_altar_and_bridges.json \
  03_b8_sw_goron_outpost_camp.json \
  04_b9_se_caldera_wolf_dig_and_garo_pass.json; do
  "$Z3ED" overworld-set-tiles --rom="$LIVE" \
    --changes="$PLAN_DIR/$plan" --check-placements --fail-on-placement-error \
    --summary-only --experimental-page-tile16 --format=json
  "$Z3ED" overworld-set-tiles --rom="$LIVE" \
    --changes="$PLAN_DIR/$plan" --check-placements --fail-on-placement-error \
    --summary-only --experimental-page-tile16 --allow-project-rom --write --format=json
done

# 4. Verify diff scope (ONLY 0xB0/0xB1/0xB8/0xB9 tile16; 0 foreign maps) & reconcile
"$Z3ED" overworld-map-diff --rom="$LIVE" --baseline="$BACKUP" --all --format=json
python3 Scripts/Agents/promote_live_rom.py reconcile --rebuild --apply
```
