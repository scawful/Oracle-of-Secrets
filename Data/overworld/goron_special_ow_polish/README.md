# Special Overworld Goron Coast / Volcanic Caldera (`$B0/$B1/$B8/$B9`) Pass 2 — Tight Zelda-Guided 3-Phase Progression Funnel

Declarative `"before"`-guarded native `z3ed overworld-set-tiles` plans targeting the live editable ROM baseline (`#173`):
- **Baseline Live ROM SHA-256:** `17067644dcf4e239bf96db019dace6ec94a83ff5a511c6935a5db8bcac6c3b47` (`SHA-1: f4e7b135a58f88f18405c591fb16e8b628541088`)
- **Rehearsed Post-Apply Scratch ROM SHA-256:** `65c803174ccc9d1ff830d199b44f9352f46e2a7107736e0ba1fdd46522225671` (`SHA-1: 7c7df8309a517fcb4b8007f2584503ae4d883605`)
- **Coordinated Seam Contract with `OW $36/$37/$3E/$3F` Pass 4 (`agy/ow36-redrock-layout-1214`):**
  - **South Seam (`$3F ↔ $B8`, `y=52..55`):** **ONLY Phase 1 (Pre-Glove) Entry Highway** — funnels Link directly from `$35 -> D6 Quarry -> Village Ladder -> South Bridge` into **`$B8` Goron Outpost Camp**!
  - **Mid Seam (`$37 ↔ $B0`, `y=20..22`):** **Phase 2 (Post-Power-Glove) Return Shortcut** — hermetically sealed pre-Glove by **Gate 1 (`0x020F` at `(2, 21..22)`)**; unlocks direct high-road return to D6 after Shrine of Power!
  - **North Seam (`$37 ↔ $B0`, `y=7..8`):** **Phase 2 (Post-Power-Glove) Upper Mesa Shortcut** — hermetically sealed pre-Glove by **Gate 2 (`0x020F` at `(2, 7..8)`)**; unlocks fast return to Great Fairy `$5E` & D6!
  - All outer borders (`col 0` / `col 63` / `y=0..1` / `y=62..63`) remain **100% untouched** (`0` seam errors).
- **Special Overworld (`$80–$BF`) Goron Inventory:**
  - **`$B0/$B1/$B8/$B9` (`sw-set-b0-b1-b8`, Large 64×64):** Overhauled here (`383` guarded cells across 4 modular plans).
  - **`$B2/$BA` (`sw-set-b2-ba`, Tall 32×64):** Biggoron Summit & Garo Outpost — kept untouched (`0px` diff, held per `decisions.org:36–67, 2990, 3060`); both east crossings preserved & framed.
- **Native Gate & Tile16 Scope:** `0` new Tile16s, `0` GFX/palette edits, `0` Python ROM writers, `0` live ROM writes. Uses real native **`0x020F` Power Glove Lv1 liftable quartz boulders** (`qts=['52']`, `bank1b:small_light_rock_match`, reveals clean walkable `0x0DCA` via `liftables_palette_fix.asm`), `0xBE1/0xBE2/0x783/0xBE0` carved monoliths, `0xEC2/0xEC3/0xEC4` sanctuary steps, and `0x0FF2` (`WolfDig_CustomTile16`).

## Unified 3-Phase Zelda Progression Loop
1. **Phase 1 — Pre-Power-Glove Golden Spine (GOLD):**
   - Enter via **`$3F → $B8` South Coast Road** into **Goron Outpost Camp** (`(11,44)` Camp Elder `$02BA`, `(14,49)` Trainer `$02BE/$02BF`, `(6,49)` Young Goron `$02BB`).
   - **Gate 3 (`(16, 44..45)` at SW Lava Bridge)** seals the ENTIRE eastern caldera (`$B9`, `$B1`, Darmani, Twin Caves, Wolf Dig, `$B2`, `$BA`); **Gate 4 (`(15, 35)` above Stair #6)** seals the redundant eastern Outpost stair.
   - Link follows ONE unmistakable guided ascent: **Outpost Stair #5 `(8..10, 36..40)`** -> tightened western canyon past `Deadrock (6,29)` -> **Shrine Scout `(10,20)` (`$01B2`)** & preview of **Cave `0x0B` (`$83` Big Key Door)** -> around the lava bend -> **SHRINE OF POWER MAIN PORTAL `0x09` (`(21,21) -> $84 -> $74` POWER GLOVE `0x1B`!)**.
2. **Phase 2 — Post-Power-Glove Unlocks (CYAN):**
   - Lift **Gate 4 `(15, 35)`** for express drop down Stair #6 straight onto **Gate 3 (`SW Lava Bridge (16, 44..45)`)**! *(Lifting **Gate 1 `(2, 21..22)`** & **Gate 2 `(2, 7..8)`** opens direct mid & north high-road returns back to `$37 -> D6`!)*
   - Lift **Gate 3** -> cross SW Lava Bridge -> funnel south-east around the **new `$B9` Switchback Bastion (`27..32, 41..45` + rocky shoulder `25..26, 41..42`)** past `Deadrock (28,49)` & **Curled Boulder Goron `(38,47)` (`$02BC`)** -> discover **unburied real ASM Wolf Dig cache `0x0FF2` at `(50, 55)` (`100 Rupees`)** -> climb **SE Stair #9** & **Central Stair #7** -> cross **West Lava Bridge** -> **Cliff Scout `(44,21)` (`$02C0`)**:
     - Climb **Stair #4** -> **DARMANI'S TWIN-PILLAR SPIRIT ALTAR `(48,12)`** (`decisions.org:2205`, Lens + Song of Healing -> **GORON MASK `0x0B`!**).
     - Climb **Stair #2** -> **Twin Shrine Caves (`0x05/$86`, `0x03/$76` -> Big Key `$75` -> return to `0x0B/$83/$73` Red Pendant!)**.
3. **Phase 3 — Goron Mask Routes (ORANGE):**
   - Cross East Lava Bridge -> **`$B1 → $B2` Biggoron Summit** (Goron Mask + Broken Greatblade -> Summit Ore).
   - Spiked Roll east across **`$B9 → $BA` Garo Outpost Pass** (`$B2 (8,49)` Spiked Roll gate -> Garo Mask + Heart Piece), then take Gates 1/2 straight back to **D6 Goron Mines**.

## Modular Plans (`383` Guarded Tile16 Edits)
1. `01_b0_nw_shrine_approach.json` (`88` edits) — North cliff cap `(14, 2..4)`, Gate 2 (`(2, 7..8)` `0x020F` + rocky shoulder `(1..2, 9..12)`), Gate 1 (`(2, 21..22)` `0x020F` + flush 5-high Western Canyon Outcrop `(1..4, 23..27)` + ridge spine `(1..2, 28..33)`), straightened central lava bank `(27..30, 24..27)`, and Shrine of Power ceremonial monolith forecourt `(19/24, 23..24)`.
2. `02_b1_ne_darmani_altar_and_bridges.json` (`75` edits) — Darmani's Twin-Pillar Spirit Altar (`(47..52, 5..13)`, 3-tile monoliths + walkable `0xEC2/0xEC3/0xEC4` steps + lower plinths), Twin Caves plateau border polish, East Bridge abutment fix `(49, 24)`, and `$B1 -> $B2` Biggoron Pass framing.
3. `03_b8_sw_goron_outpost_camp.json` (`96` edits) — Collapses hollow western cliff tube `(1..4, 34..50)` into solid mountain buttress (eliminates Component 2's 90 trapped cells), widens Epona/Spiked-Roll coast road through Outpost Camp, adds **Gate 3 (`SW Lava Bridge (16, 44..45)` `0x020F` + symmetric gatehouse)** and **Gate 4 (`Stair #6 top (15, 35)` `0x020F` + plinths)**.
4. `04_b9_se_caldera_wolf_dig_and_garo_pass.json` (`124` edits) — Adds **6-wide `$B9` Switchback Bastion (`27..32, 41..45` + natural rocky shoulder `25..26, 41..42`)**, cleans SE lava stub into 1-tile stepped shore (`0` `CURV-002`), removes crab-pincer cliff arms above Stair #9, **unburies & activates real ASM `!WolfDig_CalderaShore` `(50, 55)` (`0x0FF2`)** with pixel-exact lava corners `(48, 59..61)`, smooths Caldera Trail, and frames `$B9 -> $BA` Garo Pass.

## Protected & Untouched
- **All 9 approved `$B0` mountain stair assemblies (`preview-v1.json`, `135/135` tiles)** — 0 tiles touched.
- **All outer borders/seams (`x=0, x=63, y=0..1, y=62..63`)**, all 4 entrances/exits, all 3 lava bridges, all 21 sprites (`42` p1+p2 placements), and all 188 foreign maps (`0px` diff).

## Dual-Phase Verification Summary (Scratch ROM `65c803174ccc9d1f...`)
- **Live ROM read-only dry-run (`17067644...`):** 4/4 plans PASS (`0` problems, `42/42` OK placements), live SHA unchanged.
- **`z3ed overworld-walk --map=0xB0 --body=link` Dual-Phase Mathematical Proof:**
  - **Phase 1 Pre-Glove (`--walkable=00,22,48,64`, `0x020F` SOLID):** `comp 0 = 2,822 cells`, touches **ONLY `W:51-61` (`$3F` South Coast Road)**; reaches **9/9 Phase-1 landmarks** (Outpost Camp Elder/Trainer/Young, Shrine Scout, Cave `0x0B`, **Shrine of Power `0x09` Power Glove**, NW & SW Collectibles); **13/13 Phase-2/3 landmarks cleanly GATED** (`$37` Mid/North seams, Curled Boulder Goron, Wolf Dig `(50,55)`, Cliff Scout, Darmani Altar, Twin Caves `0x05`/`0x03`, `$B2` & `$BA` East Passes)!
  - **Phase 2 Post-Power-Glove (`--walkable=00,22,48,64,52`, `0x020F` LIFTED):** **1 single unified component (`7,111 cells`, `edges=['W:5-61','E:25-50']`)**; **22/22 landmarks REACHABLE (`0` blocked, `0` softlocks)**!
- `overworld-map-diff --all`: `192` compared; ONLY `0xB0, 0xB1, 0xB8, 0xB9` (`tile16` only; `0px` foreign diff).
- `overworld-validate --include-tail --check-tile16`: `192/192` Valid; `overworld-doctor`: `0/0/0`.
- `check_ow_grammar.py --maps B0,B1,B8,B9`: **`ERROR=0, WARN=9`** (identical to live baseline).
- `check_placement_ground.py --maps B0,B1,B8,B9`: **`42/42 OK, 0 ERROR, 0 WARN`**.
- `check_overworld_seams.py --maps 37,3F,A8,A9,B0,B1,B8,B9,B2,BA`: **`0 error seams (0 tiles)`**.
- **Scope honesty:** Static, native `z3ed`, and `2×/3×` rendered proofs only; earned blank-SRAM controller playtest pending sole operator (`140ebd6d`). `!WolfDig_CalderaRidge (9,1)` remains inside the sealed north border wall (`y=0..4`) as a separate ASM-only follow-up.

## Guarded Live-Write Sequence (Requires Scawful/Lead Approval)
```bash
set -euo pipefail
Z3ED=/Users/scawful/.local/yaze/dev/current/z3ed
LIVE=/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom
EXPECTED_SHA=17067644dcf4e239bf96db019dace6ec94a83ff5a511c6935a5db8bcac6c3b47
PLAN_DIR=Data/overworld/goron_special_ow_polish

python3 Scripts/Agents/promote_live_rom.py preflight
ACTUAL_SHA=$(shasum -a 256 "$LIVE" | awk '{print $1}')
test "$ACTUAL_SHA" = "$EXPECTED_SHA" || { echo "SHA mismatch: $ACTUAL_SHA"; exit 1; }

BACKUP="/tmp/live_pre_goron_special_ow_p2_${ACTUAL_SHA:0:8}.sfc"
cp "$LIVE" "$BACKUP"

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

"$Z3ED" overworld-map-diff --rom="$LIVE" --baseline="$BACKUP" --all --format=json
python3 Scripts/Agents/promote_live_rom.py reconcile --rebuild --apply
```
